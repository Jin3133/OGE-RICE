"""OGE batch import, confirmation, and immutable assessment history."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from time import monotonic, sleep
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Header
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oge_main.api.dependencies import database_session_factory, get_database_session
from oge_main.api.errors import ApiProblem
from oge_main.application.oge_assessment import (
    ASSESSMENT_ID,
    RESOURCE_TYPE,
    AssessmentConfirmation,
    AssessmentInputs,
    OgeAssessment,
    derive_assessment,
    estimate_candidate_scenario,
)
from oge_main.infrastructure.database.models import (
    AuditEventRow,
    OgeAssessmentVersionRow,
    OperationRow,
    ResourceHeadRow,
)
from oge_main.infrastructure.oge_candidate_stats import (
    SCENES,
    OgeLiveRunStats,
    OgeStatsError,
    fetch_verified_batch,
)
from oge_main.infrastructure.oge_live_run import (
    OgeLiveCredentials,
    live_enabled,
    live_service_name,
    load_credentials,
    poll_run,
    submit_run,
)

router = APIRouter(prefix="/oge/assessments/jiangxia-v3", tags=["oge-assessments"])
DatabaseSession = Annotated[Session, Depends(get_database_session)]
LIVE_OPERATION = "jiangxia_oge_service_run"


class LiveOperation(BaseModel):
    operation_id: str
    status: str
    process_id: str | None
    service_name: str | None
    assessment_revision: int | None
    error_code: str | None
    error_message: str | None


class LiveStatus(BaseModel):
    enabled: bool
    latest: LiveOperation | None


def _live_view(row: OperationRow) -> LiveOperation:
    return LiveOperation(
        operation_id=row.operation_id,
        status=row.status,
        process_id=(row.result_summary or {}).get("process_id"),
        service_name=(row.request_payload or {}).get("oge_service"),
        assessment_revision=row.target_revision,
        error_code=row.error_code,
        error_message=row.error_message,
    )


def _current(session: Session) -> OgeAssessment | None:
    head = session.get(ResourceHeadRow, (RESOURCE_TYPE, ASSESSMENT_ID))
    if head is None:
        return None
    row = session.get(OgeAssessmentVersionRow, (ASSESSMENT_ID, head.current_revision))
    if row is None:
        raise ApiProblem(500, "ASSESSMENT_VERSION_MISSING", "找不到已登记的江夏成果版本")
    return OgeAssessment.model_validate(row.snapshot)


def _append(session: Session, snapshot: OgeAssessment, actor: str, action: str) -> None:
    session.add(
        OgeAssessmentVersionRow(
            assessment_id=ASSESSMENT_ID,
            revision=snapshot.revision,
            snapshot=snapshot.model_dump(mode="json"),
        )
    )
    session.add(
        AuditEventRow(
            event_id=f"audit_{uuid4().hex}",
            occurred_at=snapshot.updated_at,
            actor_id=actor,
            request_id=f"assessment_{uuid4().hex}",
            action=action,
            resource_type=RESOURCE_TYPE,
            resource_id=ASSESSMENT_ID,
            resource_revision=snapshot.revision,
            summary={"reason": snapshot.reason, "status": snapshot.status},
        )
    )


def _database_error(session: Session) -> ApiProblem:
    session.rollback()
    return ApiProblem(503, "ASSESSMENT_DATABASE_UNAVAILABLE", "江夏成果数据库暂不可用")


def _lock_head(session: Session) -> ResourceHeadRow | None:
    return session.scalar(
        select(ResourceHeadRow)
        .where(
            ResourceHeadRow.resource_type == RESOURCE_TYPE,
            ResourceHeadRow.resource_id == ASSESSMENT_ID,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _publish_live_result(session: Session, row: OperationRow, source: OgeLiveRunStats) -> None:
    now = datetime.now(UTC)
    session.execute(
        insert(ResourceHeadRow).values(
            resource_type=RESOURCE_TYPE, resource_id=ASSESSMENT_ID,
        current_revision=1, updated_at=now,
        ).on_conflict_do_nothing(index_elements=["resource_type", "resource_id"])
    )
    head = _lock_head(session)
    if head is None:
        raise RuntimeError("assessment head missing")
    current = _current_if_exists(session, head)
    defaults = None
    # The route fixes both 2025 scenes and this 1-km unit. Never carry a one-off
    # manual area forward: the area of a new result always comes from that result.
    if current and current.source.unit_id == source.unit_id and any(
        (current.crop_context, current.stage_review, current.quota_review)
    ):
        defaults = AssessmentInputs(
            crop_context=current.crop_context,
            stage_review=current.stage_review,
            quota_review=current.quota_review,
        )
    snapshot = derive_assessment(source, defaults=defaults)
    if current:
        snapshot = snapshot.model_copy(update={
            "revision": head.current_revision + 1,
            "previous_revision": head.current_revision,
        })
    _append(session, snapshot, "oge_live_service", "oge_assessment.live_result_added")
    head.current_revision = snapshot.revision
    head.updated_at = snapshot.updated_at
    row.target_revision = snapshot.revision
    row.status = "succeeded"
    row.finished_at = snapshot.updated_at
    session.commit()


def _current_if_exists(session: Session, head: ResourceHeadRow) -> OgeAssessment | None:
    row = session.get(OgeAssessmentVersionRow, (ASSESSMENT_ID, head.current_revision))
    return OgeAssessment.model_validate(row.snapshot) if row else None


def _run_live(operation_id: str, credentials: OgeLiveCredentials) -> None:
    factory = database_session_factory()
    process_id = None
    try:
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is None or row.status != "queued":
                return
            row.status = "running"
            row.started_at = datetime.now(UTC)
            session.commit()

        # Deliberately never retry the submission, even if its connection drops.
        process_id, stats = submit_run(credentials)
        if process_id:
            with factory() as session:
                row = session.get(OperationRow, operation_id)
                row.result_summary = {"process_id": process_id}
                session.commit()
        deadline = monotonic() + 300
        while stats is None and process_id and monotonic() < deadline:
            sleep(6)
            try:
                stats = poll_run(process_id, credentials)
            except OgeStatsError as error:
                if error.code != "OGE_LIVE_POLL_UNAVAILABLE":
                    raise
        if stats is None:
            raise OgeStatsError("OGE_LIVE_TIMEOUT", "在限定时间内未取回本次统计；历史结果未变更")
        source = OgeLiveRunStats(
            **stats.model_dump(), operation_id=operation_id, process_id=process_id,
            service_name=live_service_name(),
        )
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is not None and row.status == "running":
                _publish_live_result(session, row, source)
    except (OgeStatsError, ValueError, SQLAlchemyError, RuntimeError) as error:
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is not None and row.status == "running":
                row.status = "failed"
                row.finished_at = datetime.now(UTC)
                row.error_code = error.code if isinstance(error, OgeStatsError) else "OGE_LIVE_SAVE_FAILED"
                row.error_message = str(error) if isinstance(error, OgeStatsError) else "本次结果未能登记；未更新需水"
                session.commit()


@router.get("/runs/latest", response_model=LiveStatus)
def latest_run(session: DatabaseSession) -> LiveStatus:
    row = session.scalar(
        select(OperationRow).where(OperationRow.operation_type == LIVE_OPERATION)
        .order_by(OperationRow.submitted_at.desc(), OperationRow.operation_id.desc()).limit(1)
    )
    return LiveStatus(enabled=live_enabled(), latest=_live_view(row) if row else None)


@router.post("/runs", response_model=LiveOperation, status_code=202)
def launch_run(
    session: DatabaseSession,
    background_tasks: BackgroundTasks,
    idempotency_key: Annotated[str, Header(min_length=16, max_length=100)],
) -> LiveOperation:
    operation_id = "oge_jx_" + sha256(idempotency_key.encode()).hexdigest()[:32]
    existing = session.get(OperationRow, operation_id)
    if existing:
        return _live_view(existing)
    try:
        credentials = load_credentials()
        service_name = live_service_name()
    except OgeStatsError as error:
        raise ApiProblem(error.status, error.code, str(error)) from error
    # Protect the fixed pilot from concurrent submissions under different request keys.
    session.execute(select(func.pg_advisory_xact_lock(420115, 3)))
    existing = session.get(OperationRow, operation_id)
    if existing:
        return _live_view(existing)
    active = session.scalar(select(OperationRow).where(
        OperationRow.operation_type == LIVE_OPERATION,
        OperationRow.status.in_(("queued", "running")),
    ).limit(1))
    if active:
        return _live_view(active)
    row = OperationRow(
        operation_id=operation_id, operation_type=LIVE_OPERATION, status="queued",
        submitted_by="jiangxia_web_pilot", target_resource_type=RESOURCE_TYPE,
        target_resource_id=ASSESSMENT_ID, submitted_at=datetime.now(UTC),
        request_payload={"scenes": SCENES, "oge_service": service_name},
    )
    session.add(row)
    session.commit()
    background_tasks.add_task(_run_live, operation_id, credentials)
    return _live_view(row)


@router.get("", response_model=OgeAssessment | None)
def get_current(session: DatabaseSession) -> OgeAssessment | None:
    try:
        return _current(session)
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.post("/import", response_model=OgeAssessment)
def import_batch(session: DatabaseSession) -> OgeAssessment:
    try:
        current = _current(session)
        if current is not None and (
            current.candidate_scenario is not None or current.status == "not_applicable"
        ):
            return current
        # Do not hold a transaction or lock during the remote cloud fetch.
        session.rollback()
        source = fetch_verified_batch()
        if current is not None:
            # Add the scenario to a historical assessment as a new immutable revision.
            head = _lock_head(session)
            latest = _current(session)
            if head is None or latest is None or latest.source != source:
                raise ApiProblem(409, "ASSESSMENT_SOURCE_CONFLICT", "重新读取的 OGE 成果与已登记来源不一致")
            if latest.candidate_scenario is not None or latest.status == "not_applicable":
                return latest
            updated = latest.model_copy(update={
                "revision": latest.revision + 1,
                "previous_revision": latest.revision,
                "updated_at": datetime.now(UTC),
                "candidate_scenario": estimate_candidate_scenario(source),
            })
            _append(session, updated, "oge_batch_import", "oge_assessment.candidate_scenario_added")
            head.current_revision = updated.revision
            head.updated_at = updated.updated_at
            session.commit()
            return updated
        snapshot = derive_assessment(source)
        created = session.scalar(
            insert(ResourceHeadRow)
            .values(
                resource_type=RESOURCE_TYPE,
                resource_id=ASSESSMENT_ID,
                current_revision=1,
                updated_at=snapshot.updated_at,
            )
            .on_conflict_do_nothing(index_elements=["resource_type", "resource_id"])
            .returning(ResourceHeadRow.current_revision)
        )
        if created is None:
            current = _current(session)
            if current is None:
                raise ApiProblem(409, "ASSESSMENT_IMPORT_CONFLICT", "成果正在导入，请刷新")
            return current
        _append(session, snapshot, "oge_batch_import", "oge_assessment.imported")
        session.commit()
        return snapshot
    except OgeStatsError as error:
        raise ApiProblem(error.status, error.code, "无法读取已核验的 OGE 批处理成果") from error
    except ValueError as error:
        raise ApiProblem(422, "ASSESSMENT_SOURCE_INVALID", "OGE 候选区统计无法用于此情景") from error
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.patch("", response_model=OgeAssessment)
def confirm(payload: AssessmentConfirmation, session: DatabaseSession) -> OgeAssessment:
    """Replace the confirmation snapshot at a known revision; null clears an input."""
    try:
        head = _lock_head(session)
        if head is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先导入 OGE 成果")
        if head.current_revision != payload.expected_revision:
            raise ApiProblem(
                409,
                "VERSION_CONFLICT",
                "已有更新版本，请刷新后再提交复核",
                details={"current_revision": head.current_revision},
            )
        current = _current(session)
        if current is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先导入 OGE 成果")
        try:
            updated = derive_assessment(current.source, payload)
        except ValueError as error:
            raise ApiProblem(422, "ASSESSMENT_CONFIRMATION_INVALID", str(error)) from error
        _append(session, updated, payload.reviewed_by, "oge_assessment.reviewed")
        head.current_revision = updated.revision
        head.updated_at = updated.updated_at
        session.commit()
        return updated
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.get("/versions", response_model=list[OgeAssessment])
def versions(session: DatabaseSession) -> list[OgeAssessment]:
    try:
        rows = session.scalars(
            select(OgeAssessmentVersionRow)
            .where(OgeAssessmentVersionRow.assessment_id == ASSESSMENT_ID)
            .order_by(OgeAssessmentVersionRow.revision.desc())
        )
        return [OgeAssessment.model_validate(row.snapshot) for row in rows]
    except SQLAlchemyError as error:
        raise _database_error(session) from error
