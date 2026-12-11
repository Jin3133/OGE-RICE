"""True OGE spatial workspace: immutable results, resumable jobs and mask relay."""
from __future__ import annotations

import copy
import hashlib
import logging
import re
from datetime import UTC, datetime
from functools import wraps
from hashlib import sha256
from typing import Annotated, Any, Literal
from urllib.parse import urlparse

import requests
from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oge_main.api.dependencies import database_session_factory, get_database_session
from oge_main.api.errors import ApiProblem
from oge_main.application import spatial_workspace as workspace
from oge_main.application.oge_recovery import operation_guard
from oge_main.application.yuelai_assessment import DEFAULT_QUOTA_ID, quota_options, resolve_quota
from oge_main.infrastructure import oge_irrigation as cloud
from oge_main.infrastructure.database.models import (
    AuditEventRow,
    OgeAssessmentVersionRow,
    OperationRow,
    ResourceHeadRow,
)
from oge_main.infrastructure.oge_auth import load_server_credentials
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_yuelai import live_enabled

router = APIRouter(prefix='/spatial-workspace', tags=['spatial-workspace'])
DatabaseSession = Annotated[Session, Depends(get_database_session)]
RESOURCE_TYPE = 'spatial_workspace'
ASSESSMENT_ID = 'yuelai-spatial-v1'
OPERATION_TYPE = 'spatial_workspace_business'
logger = logging.getLogger(__name__)
RETRYABLE = {'OGE_LIVE_POLL_UNAVAILABLE', 'OGE_LIVE_HTTP', 'OGE_LIVE_TLS_ERROR',
             'OGE_LIVE_AUTH_REQUIRED', 'OGE_LIVE_AUTH_EXPIRED', 'OGE_LIVE_AUTH_REJECTED', 'OGE_LIVE_AUTH_UNAVAILABLE'}


class RunRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    quota_record_id: str = Field(default=DEFAULT_QUOTA_ID, min_length=1)
    unit_ids: list[str] | None = Field(default=None, min_length=1, max_length=500)


class WorkspaceMetrics(BaseModel):
    candidate_area_mu: float = Field(ge=0)
    reference_demand_m3: float = Field(ge=0)
    unit_count: int = Field(ge=0)
    high_count: int = Field(ge=0)


class OperationView(BaseModel):
    operation_id: str
    status: Literal['queued', 'running', 'succeeded', 'failed']
    process_id: str | None
    error_message: str | None
    status_message: str | None
    revision: int | None
    updated_at: str


class WorkspaceView(BaseModel):
    model_config = ConfigDict(extra='allow')
    status: Literal['ready', 'processing', 'available', 'error']
    message: str
    revision: int | None
    updated_at: str | None
    source: dict[str, Any] | None
    mask: dict[str, Any]
    units: dict[str, Any]
    available_units: dict[str, Any]
    selected_unit_ids: list[str]
    metrics: WorkspaceMetrics
    quota_options: list[dict[str, Any]]
    quota_record_id: str
    calculation: dict[str, Any] | None
    current_operation: OperationView | None
    versions: list[dict[str, Any]]
    can_run: bool


def _manifest():
    try:
        return workspace.load_manifest()
    except (ValueError, OSError, KeyError) as error:
        raise ApiProblem(422, 'SPATIAL_SOURCE_INVALID', '当前分区统计格式有误，请检查分析任务记录') from error


def _operation_view(row):
    summary = row.result_summary or {}
    return {'operation_id': row.operation_id, 'status': row.status,
            'process_id': summary.get('process_id'), 'error_message': row.error_message,
            'status_message': summary.get('status_message'), 'revision': row.target_revision,
            'updated_at': (row.finished_at or row.started_at or row.submitted_at).isoformat()}


def _snapshot(session, revision=None):
    head = session.get(ResourceHeadRow, (RESOURCE_TYPE, ASSESSMENT_ID))
    selected = revision if revision is not None else head.current_revision if head else None
    if selected is not None:
        row = session.get(OgeAssessmentVersionRow, (ASSESSMENT_ID, selected))
        if row:
            return copy.deepcopy(row.snapshot)
    saved = workspace.read_verified_snapshot(_manifest())
    if saved and (revision is None or saved.get('revision') == revision):
        return saved
    if revision is not None:
        raise ApiProblem(404, 'SPATIAL_REVISION_NOT_FOUND', '找不到所选成果版本')
    return None


def _whole_area_summary(session):
    head = session.get(ResourceHeadRow, ('oge_assessment', 'yuelai-v5'))
    row = session.get(OgeAssessmentVersionRow, ('yuelai-v5', head.current_revision)) if head else None
    if row is None:
        return None
    source = row.snapshot
    return {'name': '悦来灌区', 'revision': source['revision'], 'candidate_area_mu': source['candidate_area_mu'],
            'reference_demand_m3': source['reference_demand_m3'], 'quota': source['quota'],
            'updated_at': source['updated_at'], 'source': source['source']}


def database_boundary(function):
    @wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except SQLAlchemyError as error:
            session = kwargs.get('session')
            if session is not None:
                session.rollback()
            raise ApiProblem(503, 'SPATIAL_DATABASE_UNAVAILABLE', '成果数据库连接中断，请重新加载页面') from error
    return call


@router.get('/current', response_model=WorkspaceView)
@database_boundary
def current(session: DatabaseSession, background_tasks: BackgroundTasks,
            revision: int | None = Query(default=None, ge=1)) -> dict:
    manifest = _manifest()
    value = _snapshot(session, revision)
    latest = session.scalar(select(OperationRow).where(OperationRow.operation_type == OPERATION_TYPE)
                            .order_by(OperationRow.submitted_at.desc()).limit(1))
    active = latest if latest and latest.status in {'queued', 'running'} else None
    if active:
        background_tasks.add_task(run_operation, active.operation_id)
    if value is None:
        summary = _whole_area_summary(session)
        value = {
            'status': 'available', 'message': '悦来全区成果已生成' if summary else '选择分析范围并运行分析',
            'revision': None, 'updated_at': summary['updated_at'] if summary else None,
            'manifest_version': (manifest or {}).get('manifest_version'),
            'source': (summary or {}).get('source'), 'mask': workspace.mask_view(manifest),
            'units': {'type': 'FeatureCollection', 'features': []},
            'metrics': {'candidate_area_mu': (summary or {}).get('candidate_area_mu', 0),
                        'reference_demand_m3': (summary or {}).get('reference_demand_m3', 0),
                        'unit_count': 0, 'high_count': 0},
            'quota_record_id': (summary or {}).get('quota', {}).get('record_id', DEFAULT_QUOTA_ID),
            'calculation': None, 'fallback_summary': summary,
        }
    value['available_units'] = (manifest or {}).get('units', {'type': 'FeatureCollection', 'features': []})
    value.setdefault('selected_unit_ids', [f['properties']['unit_id'] for f in value['available_units']['features']])
    value['current_operation'] = _operation_view(latest) if latest else None
    if active and revision is None:
        value['status'] = 'processing'
        value['message'] = 'OGE 正在更新分区需水与关注等级'
    value['can_run'] = bool(manifest) and live_enabled()
    value['quota_options'] = [q.model_dump(mode='json') for q in quota_options()]
    rows = session.scalars(select(OgeAssessmentVersionRow).where(OgeAssessmentVersionRow.assessment_id == ASSESSMENT_ID)
                           .order_by(OgeAssessmentVersionRow.revision.desc()))
    value['versions'] = [{'revision': r.revision, 'updated_at': r.snapshot['updated_at'],
                          'quota_record_id': r.snapshot['quota_record_id'], 'metrics': r.snapshot['metrics']} for r in rows]
    if not value['versions'] and value.get('revision'):
        value['versions'] = [{key: value[key] for key in ('revision', 'updated_at', 'quota_record_id', 'metrics')}]
    return value


@router.post('/runs', response_model=OperationView, status_code=202)
@database_boundary
def launch(payload: RunRequest, session: DatabaseSession, background_tasks: BackgroundTasks,
           idempotency_key: Annotated[str, Header(min_length=16, max_length=100)]) -> dict:
    manifest = _manifest()
    if not manifest:
        raise ApiProblem(409, 'SPATIAL_SOURCE_NOT_CREATED', '请先运行悦来影像与分区统计任务')
    try:
        resolve_quota(payload.quota_record_id)
    except ValueError as error:
        raise ApiProblem(422, 'SPATIAL_QUOTA_INVALID', str(error)) from error
    if not live_enabled():
        raise ApiProblem(503, 'SPATIAL_SERVICE_DISABLED', '当前环境提供已完成成果查询，在线计算由服务端启用')
    try:
        manifest = workspace.select_units(manifest, payload.unit_ids)
    except ValueError as error:
        raise ApiProblem(422, 'SPATIAL_UNITS_INVALID', str(error)) from error
    digest = workspace.manifest_digest(manifest)
    operation_id = 'oge_spatial_' + sha256(idempotency_key.encode()).hexdigest()[:32]
    session.execute(select(func.pg_advisory_xact_lock(320619, 1)))
    existing = session.get(OperationRow, operation_id)
    if existing:
        if existing.request_payload.get('manifest_sha256') != digest or existing.request_payload.get('quota_record_id') != payload.quota_record_id:
            raise ApiProblem(409, 'IDEMPOTENCY_CONFLICT', '该提交编号已用于其他分析参数')
        return _operation_view(existing)
    active = session.scalar(select(OperationRow).where(OperationRow.operation_type == OPERATION_TYPE,
        OperationRow.status.in_(('queued', 'running'))).limit(1))
    if active:
        if (active.request_payload.get('manifest_sha256') != digest
                or active.request_payload.get('quota_record_id') != payload.quota_record_id):
            raise ApiProblem(409, 'SPATIAL_OPERATION_RUNNING', '另一个分区分析正在运行，完成后可提交当前选择',
                             details={'operation_id': active.operation_id})
        return _operation_view(active)
    try:
        load_server_credentials()
    except OgeStatsError as error:
        raise ApiProblem(error.status, error.code, str(error)) from error
    parameters = workspace.business_parameters(manifest, payload.quota_record_id)
    row = OperationRow(operation_id=operation_id, operation_type=OPERATION_TYPE, status='queued',
        submitted_by='spatial_web', target_resource_type=RESOURCE_TYPE, target_resource_id=ASSESSMENT_ID,
        submitted_at=datetime.now(UTC), request_payload={
            'manifest': manifest, 'manifest_sha256': digest, 'quota_record_id': payload.quota_record_id,
            'parameters': parameters, 'service_name': cloud.SERVICE_NAME},
        result_summary={'status_message': 'OGE 分区需水分析已创建'})
    session.add(row); session.commit()
    background_tasks.add_task(run_operation, operation_id)
    return _operation_view(row)


@router.get('/operations/{operation_id}', response_model=OperationView)
@database_boundary
def get_operation(operation_id: str, session: DatabaseSession, background_tasks: BackgroundTasks):
    row = session.get(OperationRow, operation_id)
    if not row or row.operation_type != OPERATION_TYPE:
        raise ApiProblem(404, 'SPATIAL_OPERATION_NOT_FOUND', '找不到该分析任务')
    if row.status in {'queued', 'running'}:
        background_tasks.add_task(run_operation, operation_id)
    return _operation_view(row)


def _error(operation_id, error, retryable=False):
    with database_session_factory()() as session:
        row = session.get(OperationRow, operation_id, with_for_update=True)
        if not row or row.status not in {'queued', 'running'}:
            return
        row.error_code = error.code
        row.error_message = '分析服务连接中断，恢复后继续查询原任务' if retryable else str(error)
        row.result_summary = {**(row.result_summary or {}), 'status_message': row.error_message}
        if not retryable:
            row.status = 'failed'; row.finished_at = datetime.now(UTC)
        session.commit()


def run_operation(operation_id):
    factory = database_session_factory()
    with operation_guard(factory, operation_id) as acquired:
        if not acquired:
            return
        with factory() as session:
            row = session.get(OperationRow, operation_id, with_for_update=True)
            if not row or row.operation_type != OPERATION_TYPE or row.status not in {'queued', 'running'}:
                return
            parameters = row.request_payload['parameters']
            process_id = (row.result_summary or {}).get('process_id')
            if row.status == 'running' and not process_id:
                session.rollback()
                _error(operation_id, OgeStatsError('OGE_LIVE_SUBMISSION_UNCERTAIN', '本次提交连接中断，任务记录已保留，请检查平台任务中心'))
                return
            try:
                credentials = load_server_credentials()
            except OgeStatsError as error:
                session.rollback(); _error(operation_id, error, retryable=True); return
            submit = not process_id
            row.status = 'running'; row.started_at = row.started_at or datetime.now(UTC)
            row.result_summary = {**(row.result_summary or {}), 'status_message': 'OGE 正在计算分区需水与关注等级'}
            session.commit()
        result = None
        if submit:
            try:
                process_id, result = cloud.submit_run(credentials, parameters)
            except OgeStatsError as error:
                _error(operation_id, error); return
            with factory() as session:
                row = session.get(OperationRow, operation_id, with_for_update=True)
                row.result_summary = {**(row.result_summary or {}), 'process_id': process_id}
                session.commit()
        try:
            if result is None:
                result = cloud.poll_run(process_id, credentials, parameters)
            if result is None:
                return
            with factory() as session:
                row = session.get(OperationRow, operation_id, with_for_update=True)
                if not row or row.status != 'running':
                    return
                session.execute(insert(ResourceHeadRow).values(resource_type=RESOURCE_TYPE, resource_id=ASSESSMENT_ID,
                    current_revision=1, updated_at=datetime.now(UTC)).on_conflict_do_nothing(index_elements=['resource_type', 'resource_id']))
                head = session.scalar(select(ResourceHeadRow).where(ResourceHeadRow.resource_type == RESOURCE_TYPE,
                    ResourceHeadRow.resource_id == ASSESSMENT_ID).with_for_update())
                previous = session.get(OgeAssessmentVersionRow, (ASSESSMENT_ID, head.current_revision))
                revision = head.current_revision + 1 if previous else 1
                now = datetime.now(UTC)
                snapshot = workspace.assemble_workspace(row.request_payload['manifest'], result,
                    process_id=process_id, operation_id=operation_id, quota_record_id=row.request_payload['quota_record_id'],
                    revision=revision, updated_at=now.isoformat())
                if snapshot['mask'].get('url'):
                    snapshot['mask']['url'] += '?revision='+str(revision)
                session.add(OgeAssessmentVersionRow(assessment_id=ASSESSMENT_ID, revision=revision, snapshot=snapshot))
                session.add(AuditEventRow(
                    event_id='audit_spatial_'+sha256(operation_id.encode()).hexdigest()[:32],
                    occurred_at=now, actor_id=row.submitted_by, request_id=operation_id,
                    action='spatial_workspace.result_added', resource_type=RESOURCE_TYPE,
                    resource_id=ASSESSMENT_ID, resource_revision=revision,
                    summary={'source_process_id': row.request_payload['manifest']['source_process_id'],
                             'business_process_id': process_id, 'quota_record_id': row.request_payload['quota_record_id'],
                             'selected_unit_ids': snapshot['selected_unit_ids']},
                ))
                head.current_revision = revision; head.updated_at = now
                row.status = 'succeeded'; row.finished_at = now; row.target_revision = revision
                row.error_code = row.error_message = None
                row.result_summary = {**(row.result_summary or {}), 'status_message': '分区需水与关注等级已更新', 'workspace': snapshot}
                session.commit()
            try:
                workspace.write_verified_snapshot(snapshot)
            except OSError:
                logger.info('Spatial result persisted in database; static export is not writable')
        except OgeStatsError as error:
            _error(operation_id, error, retryable=error.code in RETRYABLE)
        except ValueError:
            _error(operation_id, OgeStatsError('SPATIAL_RESULT_INVALID', '本次分区结果与输入不一致，原成果继续保留'))


@router.get('/mask')
@router.get('/mask.tif', include_in_schema=False)
@database_boundary
def mask_proxy(session: DatabaseSession, range_header: Annotated[str | None, Header(alias='Range')] = None,
               revision: int | None = Query(default=None, ge=1)):
    snapshot = _snapshot(session, revision) if revision is not None else None
    mask = (snapshot or {}).get('mask') or (_manifest() or {}).get('mask') or {}
    local_path = mask.get('local_path') or mask.get('asset_path')
    checksum = mask.get('source_sha256') or mask.get('sha256')
    if local_path and checksum:
        path = (workspace.ROOT / local_path).resolve()
        allowed = (workspace.ROOT / 'data/derived/spatial-workspace').resolve()
        if path.is_relative_to(allowed) and path.is_file():
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual == checksum:
                return FileResponse(path, media_type=mask.get('media_type', 'image/tiff'),
                                    headers={'Cache-Control': 'private, max-age=3600'})
    record_id = mask.get('record_id')
    if str(record_id or '').isdigit():
        url = 'https://openge.org.cn/api/asset/algorithm-processing-result/download'
        params = {'id': record_id}
    else:
        url = mask.get('url') or ''
        if urlparse(url).scheme != 'https' or urlparse(url).hostname != 'openge.org.cn':
            raise ApiProblem(404, 'SPATIAL_MASK_NOT_FOUND', '当前成果没有可显示的提取图层')
        params = None
    try:
        headers = load_server_credentials().headers
        if range_header and re.fullmatch(r'bytes=\d*-\d*', range_header):
            headers = {**headers, 'Range': range_header}
        response = requests.get(url, params=params, headers=headers, timeout=(8, 60), stream=True, allow_redirects=False)
        if response.status_code not in {200, 206}:
            response.close()
            raise ApiProblem(502, 'SPATIAL_MASK_UPSTREAM', 'OGE 提取图层当前无法读取')
        content_type = response.headers.get('Content-Type', '').lower()
        if 'json' in content_type or 'text/html' in content_type:
            response.close()
            raise ApiProblem(502, 'SPATIAL_MASK_INVALID', 'OGE 没有返回影像图层')
    except OgeStatsError as error:
        raise ApiProblem(error.status, error.code, str(error)) from error
    except requests.RequestException as error:
        raise ApiProblem(502, 'SPATIAL_MASK_CONNECTION', '提取图层连接中断，请重新加载图层') from error
    out_headers = {key: response.headers[key] for key in ['Content-Length', 'Content-Range', 'Accept-Ranges'] if key in response.headers}
    out_headers['Cache-Control'] = 'private, max-age=3600'
    def content():
        try:
            yield from response.iter_content(chunk_size=65536)
        finally:
            response.close()
    return StreamingResponse(content(), status_code=response.status_code,
                             media_type=mask.get('media_type', 'image/tiff'), headers=out_headers)
