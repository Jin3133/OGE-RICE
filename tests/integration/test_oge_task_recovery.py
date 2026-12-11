"""PostgreSQL lock, recovery and actual process-restart checks without cloud POSTs."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from oge_main.api.routes import yuelai_assessments as routes
from oge_main.application.oge_recovery import OgeRecoveryWorker
from oge_main.infrastructure import oge_yuelai as live
from oge_main.infrastructure.database.models import Base, OgeAssessmentVersionRow, OperationRow
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials

URL = os.getenv("OGE_TEST_DATABASE_URL")
pytestmark = [pytest.mark.skipif(not URL, reason="requires PostGIS"), pytest.mark.usefixtures("cloud_business_transport")]
ROOT = Path(__file__).resolve().parents[2]
API = "/api/v1/oge/assessments/yuelai-v5"


@pytest.fixture
def recovery_store(monkeypatch):
    schema = "test_oge_recovery_" + uuid4().hex
    admin = create_engine(URL)
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(URL).update_query_dict({"options": f"-csearch_path={schema},public"})
    engine = create_engine(url, pool_pre_ping=True)
    # Public tables also exist in this developer DB. Never let checkfirst resolve
    # them through search_path and silently skip creating the isolated tables.
    Base.metadata.create_all(engine, checkfirst=False)
    with engine.connect() as connection:
        actual = connection.scalar(text("SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.oid=to_regclass('operations')"))
        assert actual == schema
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(routes, "database_session_factory", lambda: factory)
    monkeypatch.setattr(live, "load_credentials", lambda: OgeLiveCredentials("test", "test"))
    try:
        yield factory, url
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def stats():
    return live._stat_record(json.loads((ROOT / "data/quality/yuelai_oge_service_v5/oge-service-counts.geojson").read_text()))


def seed(factory, op="op-recovery", *, status="running", process_id="job-recovery-test"):
    summary = {"worker_id": "old-process", "recovery_count": 0}
    if process_id:
        summary["process_id"] = process_id
    with factory.begin() as session:
        session.add(OperationRow(
            operation_id=op, operation_type=routes.LIVE_OPERATION, status=status,
            submitted_by="recovery-test", target_resource_type=routes.RESOURCE_TYPE,
            target_resource_id=routes.assessment_key(op), submitted_at=datetime.now(UTC),
            started_at=datetime.now(UTC) if status == "running" else None,
            request_payload={"oge_service": live.SERVICE_NAME, "parameters": live.PARAMETERS},
            result_summary=summary,
        ))


def operation(factory, op="op-recovery"):
    with factory() as session:
        return session.get(OperationRow, op)


def no_submit(_):
    raise AssertionError("A recovered job must never be submitted again")


def test_managed_auth_renews_then_finishes_the_original_job(recovery_store, monkeypatch, tmp_path):
    from oge_main.infrastructure import oge_auth as auth

    factory, _ = recovery_store
    seed(factory)
    monkeypatch.setenv("OGE_APP_KEY", "auth-recovery-test")
    monkeypatch.setenv("OGE_ACCOUNT_USERNAME", "test-owner")
    monkeypatch.setenv("OGE_ACCOUNT_PASSWORD", "test-only-password")
    monkeypatch.setenv("OGE_AUTH_CACHE_DIR", str(tmp_path/"auth-cache"))
    monkeypatch.delenv("OGE_REFRESH_TOKEN", raising=False)
    monkeypatch.setattr(live, "load_credentials", auth.load_server_credentials)
    monkeypatch.setattr(live, "submit_run", no_submit)
    auth._REJECTED.clear()
    grants, polls = [], []

    class Response:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def iter_content(self, *args, **kwargs):
            yield json.dumps(self.payload).encode()

    def oauth(url, **kw):
        import base64
        grants.append(kw["params"]["grant_type"])
        claims = base64.urlsafe_b64encode(json.dumps({"exp": time.time()+3600}).encode()).decode().rstrip("=")
        return Response({"token": "header."+claims+".signature"+str(len(grants)), "refreshToken": "rotated-test-refresh"})

    def poll(method, url, **kw):
        assert method == "GET" and url.endswith("/job-recovery-test")
        polls.append(url)
        if len(polls) == 1:
            return Response({"code": 40003, "data": None})
        return Response({"code": 20000, "data": json.loads((ROOT/"data/quality/yuelai_oge_service_v5/oge-service-counts.geojson").read_text())})

    monkeypatch.setattr(auth.requests, "post", oauth)
    monkeypatch.setattr(auth.requests, "request", poll)
    routes._run_live("op-recovery")
    assert operation(factory).status == "running"
    assert operation(factory).result_summary["sync_state"] == "waiting_credentials"
    routes._run_live("op-recovery")
    done = operation(factory)
    assert done.status == "succeeded" and done.target_revision == 1
    assert done.result_summary["process_id"] == "job-recovery-test"
    assert grants == ["password", "refresh_token"] and len(polls) == 2


def test_saved_id_recovers_and_publishes_once(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory)
    monkeypatch.setattr(live, "submit_run", no_submit)
    polls = []
    def poll(job, _):
        polls.append(job)
        return None if len(polls) == 1 else stats()
    monkeypatch.setattr(live, "poll_run", poll)
    routes._run_live("op-recovery")
    pending = operation(factory)
    assert pending.status == "running" and pending.result_summary["recovery_count"] == 1
    monkeypatch.setattr(routes, "WORKER_ID", "second-process")
    routes._run_live("op-recovery")
    routes._run_live("op-recovery")
    done = operation(factory)
    assert done.status == "succeeded" and done.target_revision == 1
    assert done.result_summary["process_id"] == "job-recovery-test"
    assert done.result_summary["recovery_count"] == 2
    assert polls == ["job-recovery-test", "job-recovery-test"]
    with factory() as session:
        assert len(list(session.scalars(select(OgeAssessmentVersionRow)))) == 1


def test_two_workers_only_submit_once_and_queued_id_never_posts(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory, status="queued", process_id=None)
    entered, release = Event(), Event()
    posts = []
    def submit(_):
        posts.append("POST")
        entered.set()
        assert release.wait(5)
        return "job-single-submit", None
    monkeypatch.setattr(live, "submit_run", submit)
    monkeypatch.setattr(live, "poll_run", lambda *_: None)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(routes._run_live, "op-recovery")
        assert entered.wait(5)
        pool.submit(routes._run_live, "op-recovery").result(timeout=2)
        release.set()
        first.result(timeout=5)
    assert posts == ["POST"]
    # Even an old row incorrectly labelled queued must honor its saved job ID.
    with factory.begin() as session:
        session.get(OperationRow, "op-recovery").status = "queued"
    monkeypatch.setattr(live, "submit_run", no_submit)
    monkeypatch.setattr(live, "poll_run", lambda job, _: stats() if job == "job-single-submit" else None)
    routes._run_live("op-recovery")
    assert operation(factory).status == "succeeded"


def test_started_submission_without_id_is_not_retried(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory, process_id=None)
    monkeypatch.setattr(live, "submit_run", no_submit)
    monkeypatch.setattr(live, "poll_run", lambda *_: pytest.fail("No ID to poll"))
    routes._run_live("op-recovery")
    row = operation(factory)
    assert row.status == "failed" and row.error_code == "OGE_LIVE_SUBMISSION_UNCERTAIN"
    assert row.result_summary["sync_state"] == "manual_review"


def test_auth_and_network_failures_wait_then_resume_same_job(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory)
    monkeypatch.setattr(live, "submit_run", no_submit)
    def expired():
        raise OgeStatsError("OGE_LIVE_AUTH_EXPIRED", "test token expired")
    monkeypatch.setattr(live, "load_credentials", expired)
    routes._run_live("op-recovery")
    assert operation(factory).result_summary["sync_state"] == "waiting_credentials"
    monkeypatch.setattr(live, "load_credentials", lambda: OgeLiveCredentials("new", "new"))
    def disconnected(*_):
        raise OgeStatsError("OGE_LIVE_POLL_UNAVAILABLE", "test interruption")
    monkeypatch.setattr(live, "poll_run", disconnected)
    routes._run_live("op-recovery")
    assert operation(factory).status == "running"
    assert operation(factory).result_summary["sync_state"] == "reconnecting"
    monkeypatch.setattr(live, "poll_run", lambda *_: stats())
    routes._run_live("op-recovery")
    done = operation(factory)
    assert done.status == "succeeded" and done.error_code is None
    assert done.result_summary["process_id"] == "job-recovery-test"


def test_recovery_scanner_discovers_pending_records(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory)
    monkeypatch.setattr(live, "submit_run", no_submit)
    monkeypatch.setattr(live, "poll_run", lambda *_: stats())
    worker = OgeRecoveryWorker(lambda: factory, routes._run_live, routes.LIVE_OPERATION)
    worker.run_once()
    worker.run_once()
    assert operation(factory).status == "succeeded"


def test_queued_auth_wait_does_not_submit_until_credentials_return(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory, status="queued", process_id=None)
    monkeypatch.setattr(live, "submit_run", no_submit)
    def expired():
        raise OgeStatsError("OGE_LIVE_AUTH_EXPIRED", "expired")
    monkeypatch.setattr(live, "load_credentials", expired)
    routes._run_live("op-recovery")
    assert operation(factory).status == "queued"
    monkeypatch.setattr(live, "load_credentials", lambda: OgeLiveCredentials("new", "new"))
    posts = []
    monkeypatch.setattr(live, "submit_run", lambda _: (posts.append("POST") or "job-once", stats()))
    routes._run_live("op-recovery")
    routes._run_live("op-recovery")
    assert posts == ["POST"] and operation(factory).status == "succeeded"


def test_ambiguous_submit_http_response_is_not_reposted(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory, status="queued", process_id=None)
    posts = []
    def uncertain(_):
        posts.append("POST")
        raise OgeStatsError("OGE_LIVE_HTTP", "OGE returned HTTP 502")
    monkeypatch.setattr(live, "submit_run", uncertain)
    routes._run_live("op-recovery")
    routes._run_live("op-recovery")
    assert posts == ["POST"]
    assert operation(factory).error_code == "OGE_LIVE_SUBMISSION_UNCERTAIN"


def test_terminal_cloud_failure_preserves_previous_result(recovery_store, monkeypatch):
    factory, _ = recovery_store
    seed(factory)
    monkeypatch.setattr(live, "submit_run", no_submit)
    monkeypatch.setattr(live, "poll_run", lambda *_: stats())
    routes._run_live("op-recovery")
    with factory() as session:
        original = session.scalar(select(OgeAssessmentVersionRow)).snapshot
    seed(factory, op="op-cloud-failure", process_id="job-failed")
    with factory.begin() as session:
        row = session.get(OperationRow, "op-cloud-failure")
        row.target_resource_id = routes.assessment_key("op-recovery")
    def failed(*_):
        raise OgeStatsError("OGE_LIVE_JOB_FAILED", "controlled cloud failure")
    monkeypatch.setattr(live, "poll_run", failed)
    routes._run_live("op-cloud-failure")
    assert operation(factory, "op-cloud-failure").status == "failed"
    with factory() as session:
        versions = list(session.scalars(select(OgeAssessmentVersionRow)))
        assert len(versions) == 1 and versions[0].snapshot == original


def start_api(url, directory, port):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"),
           "OGE_DATABASE_URL": url.render_as_string(hide_password=False),
           "OGE_YUELAI_LIVE_ENABLED": "1", "OGE_RECOVERY_TEST_DIR": str(directory),
           "OGE_RECOVERY_TEST_PORT": str(port)}
    return subprocess.Popen([sys.executable, str(Path(__file__).with_name("recovery_api_harness.py"))],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wait_for(fn, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = fn()
            if value:
                return value
        except (OSError, ValueError):
            pass
        time.sleep(0.1)
    pytest.fail("Recovery condition did not arrive before deadline")


def test_real_process_restart_keeps_image_job_and_submits_business_once(recovery_store, tmp_path):
    factory, url = recovery_store
    seed(factory)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    process = start_api(url, tmp_path, port)
    base = f"http://127.0.0.1:{port}{API}"
    try:
        wait_for(lambda: operation(factory).result_summary.get("last_checked_at"))
        first_owner = operation(factory).result_summary["worker_id"]
        process.kill(); process.wait(timeout=5)
        process = start_api(url, tmp_path, port)
        wait_for(lambda: operation(factory).result_summary.get("worker_id") != first_owner)
        assert operation(factory).result_summary["process_id"] == "job-recovery-test"
        (tmp_path / "ready").touch()
        wait_for(lambda: operation(factory).status == "succeeded", timeout=15)
        with urllib.request.urlopen(base + "/runs/latest?draft_id=op-recovery") as response:
            status = json.load(response)["latest"]
        assert status["status"] == "succeeded" and status["recovery_count"] >= 2
        with urllib.request.urlopen(base + "?draft_id=op-recovery") as response:
            result = json.load(response)
        assert result["source"]["process_id"] == "job-recovery-test"
        assert result["revision"] == 1
        requests = [json.loads(line) for line in (tmp_path / "requests.jsonl").read_text().splitlines()]
        assert requests and {x["method"] for x in requests} == {"GET", "POST_BUSINESS"}
        assert {x["process_id"] for x in requests if x['method'] == 'GET'} == {"job-recovery-test"}
        assert len([x for x in requests if x['method'] == 'POST_BUSINESS']) == 1
        assert len({x["pid"] for x in requests}) == 2
    finally:
        process.kill(); process.wait(timeout=5)


def business_seed(factory, *, process_id='job-existing-business', started=True):
    seed(factory)
    source_stats = stats()
    with factory.begin() as session:
        row = session.get(OperationRow, 'op-recovery')
        row.result_summary = {**row.result_summary, 'source_stats': source_stats.to_dict(),
                              'business_process_id': process_id, 'business_submission_started': started}


def test_business_job_recovers_get_only_and_keeps_both_job_ids(recovery_store, monkeypatch):
    from oge_business_helper import service_result

    from oge_main.infrastructure import oge_irrigation as business
    factory, _ = recovery_store
    business_seed(factory)
    monkeypatch.setattr(live, 'submit_run', no_submit)
    monkeypatch.setattr(live, 'poll_run', lambda *_: pytest.fail('Image statistics are already saved'))
    monkeypatch.setattr(business, 'submit_run', lambda *_: pytest.fail('Business job already exists'))
    polls = []
    def poll(job, _, payload):
        polls.append(job)
        if len(polls) == 1:
            raise OgeStatsError('OGE_LIVE_POLL_UNAVAILABLE', 'controlled business interruption')
        return service_result(payload)
    monkeypatch.setattr(business, 'poll_run', poll)
    routes._run_live('op-recovery')
    assert operation(factory).result_summary['sync_state'] == 'reconnecting'
    monkeypatch.setattr(routes, 'WORKER_ID', 'new-business-worker')
    routes._run_live('op-recovery')
    routes._run_live('op-recovery')
    done = operation(factory)
    assert done.status == 'succeeded'
    assert polls == ['job-existing-business', 'job-existing-business']
    assert done.result_summary['process_id'] == 'job-recovery-test'
    assert done.result_summary['business_process_id'] == 'job-existing-business'
    assert done.result_summary['recovery_count'] == 2
    with factory() as session:
        snapshots = list(session.scalars(select(OgeAssessmentVersionRow)))
        assert len(snapshots) == 1
        value = snapshots[0].snapshot
        assert value['calculation']['process_id'] == 'job-existing-business'
        assert value['source']['process_id'] == 'job-recovery-test'
        assert value['attention_level'] == 'high'


def test_business_started_without_id_is_never_resubmitted(recovery_store, monkeypatch):
    from oge_main.infrastructure import oge_irrigation as business
    factory, _ = recovery_store
    business_seed(factory, process_id=None)
    monkeypatch.setattr(business, 'submit_run', lambda *_: pytest.fail('Uncertain submit must not repeat'))
    routes._run_live('op-recovery')
    routes._run_live('op-recovery')
    done = operation(factory)
    assert done.status == 'failed' and done.error_code == 'OGE_LIVE_SUBMISSION_UNCERTAIN'
    with factory() as session:
        assert not list(session.scalars(select(OgeAssessmentVersionRow)))


def test_business_failure_keeps_original_version_and_has_no_local_fallback(recovery_store, monkeypatch):
    from oge_main.infrastructure import oge_irrigation as business
    factory, _ = recovery_store
    seed(factory)
    monkeypatch.setattr(live, 'poll_run', lambda *_: stats())
    routes._run_live('op-recovery')
    with factory() as session:
        original = session.scalar(select(OgeAssessmentVersionRow)).snapshot
    with factory.begin() as session:
        row = session.get(OperationRow, 'op-recovery')
        row.status = 'running'
        row.result_summary = {**row.result_summary, 'business_process_id': 'job-business-failed'}
    def fail(*_):
        raise OgeStatsError('OGE_LIVE_JOB_FAILED', 'controlled business failure')
    monkeypatch.setattr(business, 'poll_run', fail)
    routes._run_live('op-recovery')
    assert operation(factory).status == 'failed'
    with factory() as session:
        snapshots = list(session.scalars(select(OgeAssessmentVersionRow)))
        assert len(snapshots) == 1 and snapshots[0].snapshot == original
