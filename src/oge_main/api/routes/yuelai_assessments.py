"""Yuelai personal-service jobs and versioned seasonal reference-demand results."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from hashlib import sha256
from math import isclose
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oge_main.api.dependencies import database_session_factory, get_database_session
from oge_main.api.errors import ApiProblem
from oge_main.application.oge_recovery import operation_guard
from oge_main.application.yuelai_assessment import (
    ASSESSMENT_ID,
    DEFAULT_QUOTA_ID,
    RESOURCE_TYPE,
    YuelaiAssessment,
    YuelaiConfiguration,
    YuelaiRevision,
    YuelaiTaskBinding,
    assessment_from_cloud,
    boundary_geometry,
    configuration,
    resolve_quota,
    source_from_stats,
)
from oge_main.infrastructure import oge_irrigation as business
from oge_main.infrastructure import oge_yuelai as live
from oge_main.infrastructure.database.models import (
    AnalysisTaskDraftVersionRow,
    AuditEventRow,
    OgeAssessmentVersionRow,
    OperationRow,
    ResourceHeadRow,
)
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_regional_stats import OgeRegionalStats

router = APIRouter(prefix="/oge/assessments/yuelai-v5", tags=["yuelai-assessments"])
DatabaseSession = Annotated[Session, Depends(get_database_session)]
LIVE_OPERATION = "yuelai_oge_service_run"
WORKER_ID = uuid4().hex


class TaskRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=1)


def assessment_key(draft_id: str | None) -> str:
    return ASSESSMENT_ID if draft_id is None else "yl-task:" + sha256(draft_id.encode()).hexdigest()[:32]


def _task_binding(session: Session, draft_id: str, expected_revision: int | None = None) -> YuelaiTaskBinding:
    head = session.get(ResourceHeadRow, ("analysis_task_draft", draft_id), with_for_update=True)
    if head is None:
        raise ApiProblem(404, "TASK_NOT_FOUND", "找不到已保存任务")
    if expected_revision is not None and head.current_revision != expected_revision:
        raise ApiProblem(409, "VERSION_CONFLICT", "任务已有新版本，请刷新后运行")
    task = session.get(AnalysisTaskDraftVersionRow, (draft_id, head.current_revision))
    if task is None or task.status != "draft":
        raise ApiProblem(409, "TASK_NOT_RUNNABLE", "该任务版本不可运行")
    if not (task.area_method == "reference_area" and task.source_area_id == "oge.yuelai.analysis.v1"
            and task.analysis_year == 2025 and task.season == "single_season_rice"
            and task.quota_scope == "seasonal" and task.analysis_start <= date(2025, 8, 25) <= task.analysis_end):
        raise ApiProblem(422, "TASK_SERVICE_SCOPE_MISMATCH", "请选择悦来固定范围、2025 年单季稻整季，分析时段需包含 2025-08-25 影像")
    matches = session.scalar(select(func.ST_Equals(task.geom, func.ST_SetSRID(
        func.ST_GeomFromGeoJSON(json.dumps(boundary_geometry())), 4326))))
    if not matches:
        raise ApiProblem(422, "TASK_BOUNDARY_MISMATCH", "任务范围与悦来已发布服务的边界不一致")
    try:
        quota = resolve_quota(task.quota_record_id)
    except ValueError as error:
        raise ApiProblem(422, "TASK_QUOTA_MISMATCH", str(error)) from error
    if not isclose(task.quota_value_m3_per_mu, quota.value_m3_per_mu, abs_tol=1e-8, rel_tol=0):
        raise ApiProblem(422, "TASK_QUOTA_MISMATCH", "任务定额数值与资源库记录不一致")
    return YuelaiTaskBinding(draft_id=draft_id, revision=task.revision, name=task.name,
        analysis_start=task.analysis_start, analysis_end=task.analysis_end,
        quota_record_id=quota.record_id, quota_value_m3_per_mu=quota.value_m3_per_mu)


class LiveOperation(BaseModel):
    sync_state: str | None = None
    last_checked_at: str | None = None
    recovery_count: int = 0
    status_message: str | None = None
    task: YuelaiTaskBinding | None = None
    operation_id: str
    status: str
    process_id: str | None
    business_process_id: str | None = None
    business_service_name: str | None = None
    service_name: str | None
    assessment_revision: int | None
    error_code: str | None
    error_message: str | None


class LiveStatus(BaseModel):
    enabled: bool
    latest: LiveOperation | None


def _live_view(row: OperationRow) -> LiveOperation:
    return LiveOperation(
        sync_state=(row.result_summary or {}).get("sync_state"),
        last_checked_at=(row.result_summary or {}).get("last_checked_at"),
        recovery_count=(row.result_summary or {}).get("recovery_count", 0),
        status_message=(row.result_summary or {}).get("status_message"),
        task=(row.request_payload or {}).get("task"),
        operation_id=row.operation_id, status=row.status,
        process_id=(row.result_summary or {}).get("process_id"),
        business_process_id=(row.result_summary or {}).get("business_process_id"),
        business_service_name=(row.request_payload or {}).get("business_service"),
        service_name=(row.request_payload or {}).get("oge_service"),
        assessment_revision=row.target_revision,
        error_code=row.error_code, error_message=row.error_message,
    )


def _current(session: Session, assessment_id: str = ASSESSMENT_ID) -> YuelaiAssessment | None:
    head = session.get(ResourceHeadRow, (RESOURCE_TYPE, assessment_id))
    if head is None:
        return None
    row = session.get(OgeAssessmentVersionRow, (assessment_id, head.current_revision))
    if row is None:
        raise ApiProblem(500, "ASSESSMENT_VERSION_MISSING", "找不到已登记的悦来成果版本")
    return YuelaiAssessment.model_validate(row.snapshot)


def _lock_head(session: Session, assessment_id: str = ASSESSMENT_ID) -> ResourceHeadRow | None:
    return session.scalar(select(ResourceHeadRow).where(
        ResourceHeadRow.resource_type == RESOURCE_TYPE,
        ResourceHeadRow.resource_id == assessment_id,
    ).with_for_update().execution_options(populate_existing=True))


def _append(session: Session, snapshot: YuelaiAssessment, actor: str, action: str) -> None:
    session.add(OgeAssessmentVersionRow(
        assessment_id=snapshot.assessment_id, revision=snapshot.revision,
        snapshot=snapshot.model_dump(mode="json"),
    ))
    session.add(AuditEventRow(
        event_id=f"audit_{uuid4().hex}", occurred_at=snapshot.updated_at,
        actor_id=actor, request_id=f"yuelai_{uuid4().hex}", action=action,
        resource_type=RESOURCE_TYPE, resource_id=snapshot.assessment_id,
        resource_revision=snapshot.revision,
        summary={"reason": snapshot.reason, "status": snapshot.status,
                 "quota_record_id": snapshot.quota.record_id,
                 "process_id": snapshot.source.process_id,
                 "business_process_id": snapshot.calculation.process_id if snapshot.calculation else None,
                 "rules_version": snapshot.calculation.rules_version if snapshot.calculation else None},
    ))


def _database_error(session: Session) -> ApiProblem:
    session.rollback()
    return ApiProblem(503, "ASSESSMENT_DATABASE_UNAVAILABLE", "悦来成果数据库暂不可用")


def _publish_live_result(
    session: Session, row: OperationRow, stats: OgeRegionalStats, process_id: str | None,
    result: business.IrrigationResult, business_process_id: str,
) -> None:
    assessment_id = row.target_resource_id or ASSESSMENT_ID
    task = YuelaiTaskBinding.model_validate(row.request_payload["task"]) if row.request_payload.get("task") else None
    now = datetime.now(UTC)
    session.execute(insert(ResourceHeadRow).values(
        resource_type=RESOURCE_TYPE, resource_id=assessment_id,
        current_revision=1, updated_at=now,
    ).on_conflict_do_nothing(index_elements=["resource_type", "resource_id"]))
    head = _lock_head(session, assessment_id)
    if head is None:
        raise RuntimeError("assessment head missing")
    previous = session.get(OgeAssessmentVersionRow, (assessment_id, head.current_revision))
    current = YuelaiAssessment.model_validate(previous.snapshot) if previous else None
    expected = row.request_payload.get("expected_result_revision")
    if expected is not None and (current is None or current.revision != expected):
        raise OgeStatsError("OGE_BUSINESS_VERSION_CONFLICT", "成果版本已更新，本次云端结果未覆盖新版本", 409)
    feedback = row.request_payload.get("feedback") or {}
    original = row.request_payload.get("source_snapshot")
    source = (YuelaiAssessment.model_validate(original).source if original else
        source_from_stats(stats, operation_id=row.operation_id, process_id=process_id,
                          service_name=row.request_payload["oge_service"]))
    snapshot = assessment_from_cloud(
        source, result, business_process_id=business_process_id,
        business_operation_id=row.operation_id,
        request_sha256=business.request_digest(row.request_payload["business_parameters"]),
        revision=head.current_revision + 1 if current else 1,
        previous_revision=head.current_revision if current else None,
        quota_record_id=row.request_payload["quota_record_id"],
        assessment_id=assessment_id, task=task,
        **({"reviewed_by": feedback["reviewed_by"], "reason": feedback["reason"]} if feedback else {}),
    )
    _append(session, snapshot, feedback.get("reviewed_by", "oge_yuelai_service"),
            "yuelai_assessment.quota_revised" if feedback else "yuelai_assessment.live_result_added")
    head.current_revision = snapshot.revision
    head.updated_at = snapshot.updated_at
    row.target_revision = snapshot.revision
    row.error_code = None
    row.error_message = None
    row.result_summary = {
        **(row.result_summary or {}), "sync_state": "succeeded",
        "status_message": "面积与需水成果已保存", "last_checked_at": snapshot.updated_at.isoformat(),
        "process_id": process_id, "candidate_area_m2": snapshot.source.candidate_area_m2,
        "positive_pixels": stats.positive_pixels,
        "reference_demand_m3": snapshot.reference_demand_m3,
        "business_process_id": business_process_id, "business_phase": "succeeded",
        "attention_level": snapshot.attention_level,
    }
    row.status = "succeeded"
    row.finished_at = snapshot.updated_at
    # One transaction publishes the source, demand, head and operation status together.
    session.commit()


RETRYABLE_POLL_ERRORS = {
    "OGE_LIVE_POLL_UNAVAILABLE", "OGE_LIVE_HTTP", "OGE_LIVE_TLS_ERROR",
    "OGE_LIVE_AUTH_REQUIRED", "OGE_LIVE_AUTH_EXPIRED", "OGE_LIVE_AUTH_REJECTED",
    "OGE_LIVE_AUTH_UNAVAILABLE",
}
AUTH_ERRORS = {"OGE_LIVE_AUTH_REQUIRED", "OGE_LIVE_AUTH_EXPIRED", "OGE_LIVE_AUTH_REJECTED", "OGE_LIVE_AUTH_UNAVAILABLE"}


def _record_sync_error(factory, operation_id: str, error: OgeStatsError, *, retryable: bool):
    with factory() as session:
        row = session.get(OperationRow, operation_id, with_for_update=True)
        if row is None or row.status not in {"queued", "running"}:
            return
        phase = "waiting_credentials" if error.code in AUTH_ERRORS else "reconnecting"
        if not retryable:
            row.status = "failed"
            row.finished_at = datetime.now(UTC)
            phase = "manual_review" if error.code == "OGE_LIVE_SUBMISSION_UNCERTAIN" else "failed"
        row.error_code, row.error_message = error.code, str(error)
        row.result_summary = {
            **(row.result_summary or {}), "sync_state": phase,
            "last_checked_at": datetime.now(UTC).isoformat(),
            "status_message": (("分析服务正在恢复授权，将继续查询原任务"
                                if (row.result_summary or {}).get("process_id") else "分析服务正在恢复授权，完成后继续处理") if phase == "waiting_credentials"
                               else "连接恢复后将继续查询原任务" if retryable else str(error)),
        }
        session.commit()


def _reconcile_business(operation_id: str):
    """Advance the second cloud job, with its own durable submit marker and ID."""
    factory = database_session_factory()
    with factory() as session:
        row = session.get(OperationRow, operation_id, with_for_update=True)
        if row is None or row.status not in {"queued", "running"}:
            return
        summary = dict(row.result_summary or {})
        request = dict(row.request_payload or {})
        stats = OgeRegionalStats(**summary["source_stats"])
        source_process_id = summary.get("process_id")
        process_id = summary.get("business_process_id")
        source = source_from_stats(stats, operation_id=operation_id, process_id=source_process_id,
                                   service_name=request["oge_service"])
        if "quota_record_id" not in request:
            current = _current(session, row.target_resource_id or ASSESSMENT_ID)
            request["quota_record_id"] = (request.get("task") or {}).get("quota_record_id") or (
                current.quota.record_id if current else DEFAULT_QUOTA_ID)
        if "business_parameters" not in request:
            request["business_parameters"] = business.parameters(source.model_dump(), request["quota_record_id"])
        request["business_service"] = business.SERVICE_NAME
        payload = request["business_parameters"]
        if summary.get("business_submission_started") and not process_id:
            session.rollback()
            _record_sync_error(factory, operation_id, OgeStatsError(
                "OGE_LIVE_SUBMISSION_UNCERTAIN", "需水与分级提交已开始但尚未保存任务号，未重复提交",
            ), retryable=False)
            return
        try:
            credentials = live.load_credentials()
        except OgeStatsError as error:
            session.rollback()
            _record_sync_error(factory, operation_id, error, retryable=True)
            return
        should_submit = not process_id
        summary.update({"business_submission_started": True, "business_phase": "submitting" if should_submit else "polling",
                        "sync_state": "business_submitting" if should_submit else "business_polling",
                        "status_message": "OGE 正在计算参考需水与关注等级",
                        "recovery_count": summary.get("recovery_count", 0) + int(summary.get("worker_id") != WORKER_ID),
                        "worker_id": WORKER_ID, "last_checked_at": datetime.now(UTC).isoformat()})
        row.request_payload = request
        row.result_summary = summary
        row.status = "running"
        row.started_at = row.started_at or datetime.now(UTC)
        session.commit()

    result = None
    if should_submit:
        try:
            process_id, result = business.submit_run(credentials, payload)
        except (OgeStatsError, ValueError) as error:
            if not isinstance(error, OgeStatsError) or error.code not in AUTH_ERRORS | {"OGE_LIVE_UPSTREAM_REJECTED"}:
                error = OgeStatsError("OGE_LIVE_SUBMISSION_UNCERTAIN", "需水与分级提交未取得可确认任务号，未自动重发")
            _record_sync_error(factory, operation_id, error, retryable=False)
            return
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is None or row.status != "running":
                return
            row.result_summary = {**row.result_summary, "business_process_id": process_id,
                                  "business_phase": "polling", "sync_state": "business_polling"}
            session.commit()
    try:
        if result is None:
            result = business.poll_run(process_id, credentials, payload)
        if result is None:
            return
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is None or row.status != "running":
                return
            _publish_live_result(session, row, stats, source_process_id, result, process_id)
    except OgeStatsError as error:
        _record_sync_error(factory, operation_id, error, retryable=error.code in RETRYABLE_POLL_ERRORS)
    except ValueError:
        _record_sync_error(factory, operation_id, OgeStatsError(
            "OGE_BUSINESS_OUTPUT_INVALID", "本次云端需水与分级结果未通过校验，原成果保持可用",
        ), retryable=False)


def _reconcile_locked(operation_id: str):
    factory = database_session_factory()
    credentials = None
    should_submit = False
    with factory() as session:
        row = session.get(OperationRow, operation_id)
        business_ready = (row is not None and row.operation_type == LIVE_OPERATION
                          and row.status in {"queued", "running"} and "source_stats" in (row.result_summary or {}))
    if business_ready:
        _reconcile_business(operation_id)
        return
    with factory() as session:
        row = session.get(OperationRow, operation_id, with_for_update=True)
        if row is None or row.operation_type != LIVE_OPERATION or row.status not in {"queued", "running"}:
            return
        summary = dict(row.result_summary or {})
        process_id = summary.get("process_id")
        if process_id:
            # A saved job ID always wins over the queued/running label: GET only.
            recovered = summary.get("worker_id") != WORKER_ID
            summary.update({
                "worker_id": WORKER_ID,
                "recovery_count": summary.get("recovery_count", 0) + int(recovered),
                "sync_state": "recovering" if recovered else "polling",
                "status_message": "已恢复，继续查询原 OGE 任务" if recovered else "正在查询 OGE 计算进度",
            })
            row.status = "running"
        elif row.status == "running":
            # POST may have reached OGE before the old process saved its response.
            session.rollback()
            _record_sync_error(factory, operation_id, OgeStatsError(
                "OGE_LIVE_SUBMISSION_UNCERTAIN",
                "提交已开始但尚未保存 OGE 任务号，需核对平台任务记录后处理，未重复提交",
            ), retryable=False)
            return
        else:
            try:
                credentials = live.load_credentials()
            except OgeStatsError as error:
                session.rollback()
                _record_sync_error(factory, operation_id, error, retryable=True)
                return
            # Commit the durable submit marker BEFORE making the external POST.
            row.status = "running"
            row.started_at = row.started_at or datetime.now(UTC)
            summary.update({"worker_id": WORKER_ID, "sync_state": "submitting",
                            "status_message": "正在向 OGE 提交计算"})
            should_submit = True
        row.result_summary = summary
        session.commit()

    stats = None
    if should_submit:
        try:
            process_id, stats = live.submit_run(credentials)
        except OgeStatsError as error:
            if error.code not in AUTH_ERRORS | {"OGE_LIVE_UPSTREAM_REJECTED"}:
                error = OgeStatsError(
                    "OGE_LIVE_SUBMISSION_UNCERTAIN",
                    "本次提交未取得可确认的 OGE 任务号，需核对平台记录后处理，未自动重新提交",
                )
            _record_sync_error(factory, operation_id, error, retryable=False)
            return
        except ValueError:
            _record_sync_error(factory, operation_id, OgeStatsError(
                "OGE_LIVE_SUBMISSION_UNCERTAIN", "OGE 提交响应未通过校验，需核对平台记录后处理",
            ), retryable=False)
            return
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if row is None or row.status != "running":
                return
            row.result_summary = {**(row.result_summary or {}), "process_id": process_id,
                                  "sync_state": "polling", "status_message": "OGE 已接收，正在查询进度"}
            session.commit()

    if stats is None and process_id:
        try:
            # Refresh credentials on every step; a token update needs no process restart.
            credentials = live.load_credentials()
            stats = live.poll_run(process_id, credentials)
        except OgeStatsError as error:
            _record_sync_error(factory, operation_id, error,
                               retryable=error.code in RETRYABLE_POLL_ERRORS)
            return
        except ValueError:
            _record_sync_error(factory, operation_id, OgeStatsError(
                "OGE_LIVE_OUTPUT_INVALID", "本次 OGE 结果未通过面积与来源校验",
            ), retryable=False)
            return
    with factory() as session:
        row = session.get(OperationRow, operation_id, with_for_update=True)
        if row is None or row.status != "running":
            return
        if stats is not None:
            row.result_summary = {**(row.result_summary or {}), "source_stats": stats.to_dict(),
                                  "process_id": process_id, "business_phase": "queued",
                                  "sync_state": "business_queued", "status_message": "面积统计完成，准备云端需水与分级"}
            session.commit()
        else:
            row.error_code = row.error_message = None
            row.result_summary = {**(row.result_summary or {}), "sync_state": "polling",
                                  "last_checked_at": datetime.now(UTC).isoformat(),
                                  "status_message": "正在查询原 OGE 任务，等待计算完成"}
            session.commit()
    if stats is not None:
        _reconcile_business(operation_id)


def _operation_guard(operation_id: str):
    return operation_guard(database_session_factory(), operation_id)


def _run_live(operation_id: str):
    # Background response and startup scanner may race; only one may reconcile.
    with _operation_guard(operation_id) as acquired:
        if acquired:
            _reconcile_locked(operation_id)


@router.get("/configuration", response_model=YuelaiConfiguration)
def get_configuration(session: DatabaseSession, draft_id: str | None = Query(default=None, min_length=1, max_length=100)) -> YuelaiConfiguration:
    result = configuration()
    if draft_id is not None:
        result.task = _task_binding(session, draft_id)
        result.default_quota = resolve_quota(result.task.quota_record_id)
    return result


@router.get("/runs/latest", response_model=LiveStatus)
def latest_run(session: DatabaseSession, draft_id: str | None = Query(default=None, min_length=1, max_length=100)) -> LiveStatus:
    try:
        row = session.scalar(select(OperationRow).where(
            OperationRow.operation_type == LIVE_OPERATION,
            OperationRow.target_resource_id == assessment_key(draft_id),
        ).order_by(OperationRow.submitted_at.desc(), OperationRow.operation_id.desc()).limit(1))
        return LiveStatus(enabled=live.live_enabled(), latest=_live_view(row) if row else None)
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.get("/task-runs", response_model=list[LiveOperation])
def task_runs(session: DatabaseSession) -> list[LiveOperation]:
    rows = session.scalars(select(OperationRow).where(
        OperationRow.operation_type == LIVE_OPERATION,
        OperationRow.target_resource_id.like("yl-task:%"),
    ).order_by(OperationRow.submitted_at.desc(), OperationRow.operation_id.desc()).limit(200))
    latest = {}
    for row in rows:
        task_id = (row.request_payload or {}).get("task", {}).get("draft_id")
        if task_id and task_id not in latest:
            latest[task_id] = _live_view(row)
    return list(latest.values())


@router.post("/runs", response_model=LiveOperation, status_code=202)
def launch_run(
    session: DatabaseSession, background_tasks: BackgroundTasks,
    idempotency_key: Annotated[str, Header(min_length=16, max_length=100)],
    payload: TaskRunRequest | None = None,
) -> LiveOperation:
    assessment_id = assessment_key(payload.draft_id if payload else None)
    operation_id = "oge_yl_" + sha256((assessment_id + ":" + idempotency_key if payload else idempotency_key).encode()).hexdigest()[:32]
    def existing_view(row: OperationRow) -> LiveOperation:
        binding = (row.request_payload or {}).get("task")
        if payload and (not binding or binding["revision"] != payload.expected_revision):
            raise ApiProblem(409, "IDEMPOTENCY_CONFLICT", "该提交编号已用于另一个任务版本")
        return _live_view(row)
    try:
        existing = session.get(OperationRow, operation_id)
        if existing:
            return existing_view(existing)
        task = _task_binding(session, payload.draft_id, payload.expected_revision) if payload else None
        try:
            live.load_credentials()
            service_name = live.live_service_name()
        except OgeStatsError as error:
            raise ApiProblem(error.status, error.code, str(error)) from error
        session.execute(select(func.pg_advisory_xact_lock(320614, 5)))
        existing = session.get(OperationRow, operation_id)
        if existing:
            return existing_view(existing)
        active = session.scalar(select(OperationRow).where(
            OperationRow.operation_type == LIVE_OPERATION,
            OperationRow.status.in_(("queued", "running")),
            OperationRow.target_resource_id == assessment_id,
        ).limit(1))
        if active:
            return existing_view(active)
        uncertain = session.scalar(select(OperationRow).where(
            OperationRow.operation_type == LIVE_OPERATION,
            OperationRow.target_resource_id == assessment_id,
            OperationRow.error_code == "OGE_LIVE_SUBMISSION_UNCERTAIN",
        ).limit(1))
        if uncertain:
            raise ApiProblem(409, "OGE_LIVE_SUBMISSION_UNCERTAIN", "前次提交连接中断，需先核对 OGE 任务中心，避免重复计算",
                             details={"operation_id": uncertain.operation_id})
        current = _current(session, assessment_id)
        quota_id = task.quota_record_id if task else current.quota.record_id if current else DEFAULT_QUOTA_ID
        row = OperationRow(
            operation_id=operation_id, operation_type=LIVE_OPERATION, status="queued",
            submitted_by="yuelai_web", target_resource_type=RESOURCE_TYPE,
            target_resource_id=assessment_id, submitted_at=datetime.now(UTC),
            request_payload={"parameters": live.PARAMETERS, "oge_service": service_name,
                             "business_service": business.SERVICE_NAME, "quota_record_id": quota_id,
                             "endpoint": f"/api/management/gp-service/process/{service_name}/api",
                             "boundary_version": live.BOUNDARY_VERSION, "boundary_sha256": live.BOUNDARY_SHA256,
                             "task": task.model_dump(mode="json") if task else None},
        )
        session.add(row)
        session.commit()
        background_tasks.add_task(_run_live, operation_id)
        return _live_view(row)
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.get("", response_model=YuelaiAssessment | None)
def get_current(session: DatabaseSession, draft_id: str | None = Query(default=None, min_length=1, max_length=100)) -> YuelaiAssessment | None:
    try:
        return _current(session, assessment_key(draft_id))
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.get("/versions", response_model=list[YuelaiAssessment])
def versions(session: DatabaseSession, draft_id: str | None = Query(default=None, min_length=1, max_length=100)) -> list[YuelaiAssessment]:
    try:
        rows = session.scalars(select(OgeAssessmentVersionRow).where(
            OgeAssessmentVersionRow.assessment_id == assessment_key(draft_id),
        ).order_by(OgeAssessmentVersionRow.revision.desc()))
        return [YuelaiAssessment.model_validate(row.snapshot) for row in rows]
    except SQLAlchemyError as error:
        raise _database_error(session) from error


@router.patch("", response_model=LiveOperation, status_code=202)
def revise(payload: YuelaiRevision, session: DatabaseSession, background_tasks: BackgroundTasks,
           draft_id: str | None = Query(default=None, min_length=1, max_length=100)) -> LiveOperation:
    assessment_id = assessment_key(draft_id)
    operation_id = "oge_yl_" + sha256((assessment_id + ":feedback:" + payload.model_dump_json()).encode()).hexdigest()[:32]
    try:
        session.execute(select(func.pg_advisory_xact_lock(320614, 5)))
        existing = session.get(OperationRow, operation_id)
        if existing:
            return _live_view(existing)
        head = _lock_head(session, assessment_id)
        if head is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先运行悦来云端分析")
        if head.current_revision != payload.expected_revision:
            raise ApiProblem(409, "VERSION_CONFLICT", "已有更新版本，请刷新后提交", details={"current_revision": head.current_revision})
        current = _current(session, assessment_id)
        if current is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先运行悦来云端分析")
        try:
            resolve_quota(payload.quota_record_id)
            live.load_credentials()
            source_stats = OgeRegionalStats(**{key: getattr(current.source, key) for key in OgeRegionalStats.__dataclass_fields__})
            parameters = business.parameters(current.source.model_dump(), payload.quota_record_id)
        except OgeStatsError as error:
            raise ApiProblem(error.status, error.code, str(error)) from error
        except ValueError as error:
            raise ApiProblem(422, "YUELAI_QUOTA_INVALID", str(error)) from error
        active = session.scalar(select(OperationRow).where(
            OperationRow.operation_type == LIVE_OPERATION, OperationRow.target_resource_id == assessment_id,
            OperationRow.status.in_(("queued", "running")),
        ).limit(1))
        if active:
            raise ApiProblem(409, "ASSESSMENT_RUNNING", "当前任务正在计算，请完成后再提交反馈")
        row = OperationRow(
            operation_id=operation_id, operation_type=LIVE_OPERATION, status="queued",
            submitted_by=payload.reviewed_by, target_resource_type=RESOURCE_TYPE,
            target_resource_id=assessment_id, submitted_at=datetime.now(UTC),
            request_payload={"mode": "quota_revision", "oge_service": current.source.service_name,
                             "business_service": business.SERVICE_NAME, "business_parameters": parameters,
                             "quota_record_id": payload.quota_record_id,
                             "expected_result_revision": current.revision,
                             "source_snapshot": current.model_dump(mode="json"),
                             "task": current.task.model_dump(mode="json") if current.task else None,
                             "feedback": payload.model_dump()},
            result_summary={"source_stats": source_stats.to_dict(), "process_id": current.source.process_id,
                            "business_phase": "queued", "sync_state": "business_queued",
                            "status_message": "准备调用 OGE 更新需水与关注等级"},
        )
        session.add(row)
        session.commit()
        background_tasks.add_task(_run_live, operation_id)
        return _live_view(row)
    except SQLAlchemyError as error:
        raise _database_error(session) from error
