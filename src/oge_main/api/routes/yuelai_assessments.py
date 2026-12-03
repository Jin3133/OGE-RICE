"""Yuelai personal-service jobs and versioned seasonal reference-demand results."""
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
from oge_main.application.yuelai_assessment import (
    ASSESSMENT_ID, RESOURCE_TYPE, DEFAULT_QUOTA_ID,
    YuelaiAssessment, YuelaiConfiguration, YuelaiRevision,
    configuration, derive_assessment, source_from_stats,
)
from oge_main.infrastructure.database.models import (
    AuditEventRow, OgeAssessmentVersionRow, OperationRow, ResourceHeadRow,
)
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials
from oge_main.infrastructure.oge_regional_stats import OgeRegionalStats
from oge_main.infrastructure import oge_yuelai as live

router = APIRouter(prefix="/oge/assessments/yuelai-v5", tags=["yuelai-assessments"])
DatabaseSession = Annotated[Session, Depends(get_database_session)]
LIVE_OPERATION = "yuelai_oge_service_run"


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
        operation_id=row.operation_id, status=row.status,
        process_id=(row.result_summary or {}).get("process_id"),
        service_name=(row.request_payload or {}).get("oge_service"),
        assessment_revision=row.target_revision,
        error_code=row.error_code, error_message=row.error_message,
    )


def _current(session: Session) -> YuelaiAssessment | None:
    head = session.get(ResourceHeadRow, (RESOURCE_TYPE, ASSESSMENT_ID))
    if head is None:
        return None
    row = session.get(OgeAssessmentVersionRow, (ASSESSMENT_ID, head.current_revision))
    if row is None:
        raise ApiProblem(500, "ASSESSMENT_VERSION_MISSING", "找不到已登记的悦来成果版本")
    return YuelaiAssessment.model_validate(row.snapshot)


def _lock_head(session: Session) -> ResourceHeadRow | None:
    return session.scalar(select(ResourceHeadRow).where(
        ResourceHeadRow.resource_type == RESOURCE_TYPE,
        ResourceHeadRow.resource_id == ASSESSMENT_ID,
    ).with_for_update().execution_options(populate_existing=True))


def _append(session: Session, snapshot: YuelaiAssessment, actor: str, action: str) -> None:
    session.add(OgeAssessmentVersionRow(
        assessment_id=ASSESSMENT_ID, revision=snapshot.revision,
        snapshot=snapshot.model_dump(mode="json"),
    ))
    session.add(AuditEventRow(
        event_id=f"audit_{uuid4().hex}", occurred_at=snapshot.updated_at,
        actor_id=actor, request_id=f"yuelai_{uuid4().hex}", action=action,
        resource_type=RESOURCE_TYPE, resource_id=ASSESSMENT_ID,
        resource_revision=snapshot.revision,
        summary={"reason": snapshot.reason, "status": snapshot.status,
                 "quota_record_id": snapshot.quota.record_id,
                 "process_id": snapshot.source.process_id},
    ))


def _database_error(session: Session) -> ApiProblem:
    session.rollback()
    return ApiProblem(503, "ASSESSMENT_DATABASE_UNAVAILABLE", "悦来成果数据库暂不可用")


def _publish_live_result(
    session: Session, row: OperationRow, stats: OgeRegionalStats, process_id: str | None,
) -> None:
    now = datetime.now(UTC)
    session.execute(insert(ResourceHeadRow).values(
        resource_type=RESOURCE_TYPE, resource_id=ASSESSMENT_ID,
        current_revision=1, updated_at=now,
    ).on_conflict_do_nothing(index_elements=["resource_type", "resource_id"]))
    head = _lock_head(session)
    if head is None:
        raise RuntimeError("assessment head missing")
    previous = session.get(OgeAssessmentVersionRow, (ASSESSMENT_ID, head.current_revision))
    current = YuelaiAssessment.model_validate(previous.snapshot) if previous else None
    snapshot = derive_assessment(
        source_from_stats(stats, operation_id=row.operation_id, process_id=process_id,
                          service_name=row.request_payload["oge_service"]),
        revision=head.current_revision + 1 if current else 1,
        previous_revision=head.current_revision if current else None,
        quota_record_id=current.quota.record_id if current else DEFAULT_QUOTA_ID,
    )
    _append(session, snapshot, "oge_yuelai_service", "yuelai_assessment.live_result_added")
    head.current_revision = snapshot.revision
    head.updated_at = snapshot.updated_at
    row.target_revision = snapshot.revision
    row.result_summary = {
        "process_id": process_id, "candidate_area_m2": stats.candidate_area_m2,
        "positive_pixels": stats.positive_pixels,
        "reference_demand_m3": snapshot.reference_demand_m3,
    }
    row.status = "succeeded"
    row.finished_at = snapshot.updated_at
    # One transaction publishes the source, demand, head and operation status together.
    session.commit()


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
        # A submission is never retried: a dropped response may already have created a job.
        process_id, stats = live.submit_run(credentials)
        if process_id:
            with factory() as session:
                row = session.get(OperationRow, operation_id)
                row.result_summary = {"process_id": process_id}
                session.commit()
        deadline = monotonic() + 600
        while stats is None and process_id and monotonic() < deadline:
            sleep(6)
            try:
                stats = live.poll_run(process_id, credentials)
            except OgeStatsError as error:
                if error.code != "OGE_LIVE_POLL_UNAVAILABLE":
                    raise
        if stats is None:
            raise OgeStatsError("OGE_LIVE_TIMEOUT", "本次悦来任务在限定时间内尚未返回面积")
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is not None and row.status == "running":
                _publish_live_result(session, row, stats, process_id)
    except (OgeStatsError, ValueError, SQLAlchemyError, RuntimeError) as error:
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is not None and row.status == "running":
                row.status = "failed"
                row.finished_at = datetime.now(UTC)
                row.error_code = error.code if isinstance(error, OgeStatsError) else "OGE_YUELAI_SAVE_FAILED"
                row.error_message = str(error) if isinstance(error, OgeStatsError) else "本次悦来结果未能完成登记"
                session.commit()


@router.get("/configuration", response_model=YuelaiConfiguration)
def get_configuration() -> YuelaiConfiguration:
    return configuration()


@router.get("/runs/latest", response_model=LiveStatus)
def latest_run(session: DatabaseSession) -> LiveStatus:
    try:
        row = session.scalar(select(OperationRow).where(
            OperationRow.operation_type == LIVE_OPERATION,
        ).order_by(OperationRow.submitted_at.desc(), OperationRow.operation_id.desc()).limit(1))
        return LiveStatus(enabled=live.live_enabled(), latest=_live_view(row) if row else None)
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.post("/runs", response_model=LiveOperation, status_code=202)
def launch_run(
    session: DatabaseSession, background_tasks: BackgroundTasks,
    idempotency_key: Annotated[str, Header(min_length=16, max_length=100)],
) -> LiveOperation:
    operation_id = "oge_yl_" + sha256(idempotency_key.encode()).hexdigest()[:32]
    try:
        existing = session.get(OperationRow, operation_id)
        if existing:
            return _live_view(existing)
        try:
            credentials = live.load_credentials()
            service_name = live.live_service_name()
        except OgeStatsError as error:
            raise ApiProblem(error.status, error.code, str(error)) from error
        session.execute(select(func.pg_advisory_xact_lock(320614, 5)))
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
            submitted_by="yuelai_web", target_resource_type=RESOURCE_TYPE,
            target_resource_id=ASSESSMENT_ID, submitted_at=datetime.now(UTC),
            request_payload={"parameters": live.PARAMETERS, "oge_service": service_name},
        )
        session.add(row)
        session.commit()
        background_tasks.add_task(_run_live, operation_id, credentials)
        return _live_view(row)
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.get("", response_model=YuelaiAssessment | None)
def get_current(session: DatabaseSession) -> YuelaiAssessment | None:
    try:
        return _current(session)
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.get("/versions", response_model=list[YuelaiAssessment])
def versions(session: DatabaseSession) -> list[YuelaiAssessment]:
    try:
        rows = session.scalars(select(OgeAssessmentVersionRow).where(
            OgeAssessmentVersionRow.assessment_id == ASSESSMENT_ID,
        ).order_by(OgeAssessmentVersionRow.revision.desc()))
        return [YuelaiAssessment.model_validate(row.snapshot) for row in rows]
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.patch("", response_model=YuelaiAssessment)
def revise(payload: YuelaiRevision, session: DatabaseSession) -> YuelaiAssessment:
    try:
        head = _lock_head(session)
        if head is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先运行悦来云端分析")
        if head.current_revision != payload.expected_revision:
            raise ApiProblem(409, "VERSION_CONFLICT", "已有更新版本，请刷新后提交", details={"current_revision": head.current_revision})
        current = _current(session)
        if current is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先运行悦来云端分析")
        try:
            updated = derive_assessment(
                current.source, revision=current.revision + 1,
                previous_revision=current.revision, quota_record_id=payload.quota_record_id,
                reviewed_by=payload.reviewed_by, reason=payload.reason,
            )
        except ValueError as error:
            raise ApiProblem(422, "YUELAI_QUOTA_INVALID", str(error)) from error
        _append(session, updated, payload.reviewed_by, "yuelai_assessment.quota_revised")
        head.current_revision = updated.revision
        head.updated_at = updated.updated_at
        session.commit()
        return updated
    except SQLAlchemyError as error:
        raise _database_error(session) from error
