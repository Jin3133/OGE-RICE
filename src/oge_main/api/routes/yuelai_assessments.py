"""Yuelai personal-service jobs and versioned seasonal reference-demand results."""
from __future__ import annotations

import json
from math import isclose
from datetime import UTC, date, datetime
from hashlib import sha256
from time import monotonic, sleep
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
from oge_main.application.yuelai_assessment import (
    ASSESSMENT_ID, RESOURCE_TYPE, DEFAULT_QUOTA_ID,
    YuelaiAssessment, YuelaiConfiguration, YuelaiRevision, YuelaiTaskBinding, resolve_quota, boundary_geometry,
    configuration, derive_assessment, source_from_stats,
)
from oge_main.infrastructure.database.models import (
    AnalysisTaskDraftVersionRow, AuditEventRow, OgeAssessmentVersionRow, OperationRow, ResourceHeadRow,
)
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials
from oge_main.infrastructure.oge_regional_stats import OgeRegionalStats
from oge_main.infrastructure import oge_yuelai as live

router = APIRouter(prefix="/oge/assessments/yuelai-v5", tags=["yuelai-assessments"])
DatabaseSession = Annotated[Session, Depends(get_database_session)]
LIVE_OPERATION = "yuelai_oge_service_run"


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
    task: YuelaiTaskBinding | None = None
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
        task=(row.request_payload or {}).get("task"),
        operation_id=row.operation_id, status=row.status,
        process_id=(row.result_summary or {}).get("process_id"),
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
                 "process_id": snapshot.source.process_id},
    ))


def _database_error(session: Session) -> ApiProblem:
    session.rollback()
    return ApiProblem(503, "ASSESSMENT_DATABASE_UNAVAILABLE", "悦来成果数据库暂不可用")


def _publish_live_result(
    session: Session, row: OperationRow, stats: OgeRegionalStats, process_id: str | None,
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
    snapshot = derive_assessment(
        source_from_stats(stats, operation_id=row.operation_id, process_id=process_id,
                          service_name=row.request_payload["oge_service"]),
        revision=head.current_revision + 1 if current else 1,
        previous_revision=head.current_revision if current else None,
        quota_record_id=task.quota_record_id if task else current.quota.record_id if current else DEFAULT_QUOTA_ID,
        assessment_id=assessment_id, task=task,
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
            credentials = live.load_credentials()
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
        row = OperationRow(
            operation_id=operation_id, operation_type=LIVE_OPERATION, status="queued",
            submitted_by="yuelai_web", target_resource_type=RESOURCE_TYPE,
            target_resource_id=assessment_id, submitted_at=datetime.now(UTC),
            request_payload={"parameters": live.PARAMETERS, "oge_service": service_name,
                             "endpoint": f"/api/management/gp-service/process/{service_name}/api",
                             "boundary_version": live.BOUNDARY_VERSION, "boundary_sha256": live.BOUNDARY_SHA256,
                             "task": task.model_dump(mode="json") if task else None},
        )
        session.add(row)
        session.commit()
        background_tasks.add_task(_run_live, operation_id, credentials)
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


@router.patch("", response_model=YuelaiAssessment)
def revise(payload: YuelaiRevision, session: DatabaseSession, draft_id: str | None = Query(default=None, min_length=1, max_length=100)) -> YuelaiAssessment:
    assessment_id = assessment_key(draft_id)
    try:
        head = _lock_head(session, assessment_id)
        if head is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先运行悦来云端分析")
        if head.current_revision != payload.expected_revision:
            raise ApiProblem(409, "VERSION_CONFLICT", "已有更新版本，请刷新后提交", details={"current_revision": head.current_revision})
        current = _current(session, assessment_id)
        if current is None:
            raise ApiProblem(404, "ASSESSMENT_NOT_FOUND", "请先运行悦来云端分析")
        try:
            updated = derive_assessment(
                current.source, revision=current.revision + 1,
                previous_revision=current.revision, quota_record_id=payload.quota_record_id,
                reviewed_by=payload.reviewed_by, reason=payload.reason,
                assessment_id=assessment_id, task=current.task,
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
