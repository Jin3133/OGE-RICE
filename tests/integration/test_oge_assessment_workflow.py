"""Exercise versioned import and correction against a real PostGIS test database."""

import os
from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from oge_main.api.app import create_app
from oge_main.api.dependencies import get_database_session
from oge_main.api.routes import oge_assessments
from oge_main.infrastructure.database.models import OgeAssessmentVersionRow, ResourceHeadRow
from oge_main.infrastructure.oge_candidate_stats import (
    CROPLAND_CANDIDATE,
    OgeCandidateStats,
    OgeStatsError,
    OgeVerifiedBatchStats,
)
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials

URL = os.getenv("OGE_TEST_DATABASE_URL")
ROOT = "/api/v1/oge/assessments/jiangxia-v3"
pytestmark = pytest.mark.skipif(not URL, reason="requires a migrated PostGIS test database")


def test_import_review_recalculate_and_keep_history(monkeypatch):
    engine = create_engine(URL)
    try:
        with engine.connect() as connection, connection.begin() as outer:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                if session.get(ResourceHeadRow, ("oge_assessment", "jiangxia-v3")) is not None:
                    pytest.skip("requires an isolated test database without a Jiangxia review")

                cloud_reads = 0

                def load_cloud():
                    nonlocal cloud_reads
                    cloud_reads += 1
                    return OgeVerifiedBatchStats(
                        unit_id="JX1K_R07C05_SW", positive_pixels=37,
                        candidate_area_m2=3700, batch_task_name="test-batch",
                    )

                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                monkeypatch.setattr(oge_assessments, "fetch_verified_batch", load_cloud)
                with TestClient(app) as client:
                    assert client.get(ROOT).json() is None
                    first = client.post(f"{ROOT}/import").json()
                    assert first["revision"] == 1 and first["reference_demand_m3"] is None
                    assert first["candidate_scenario"]["reference_demand_m3"] == 1803.75
                    assert client.post(f"{ROOT}/import").json() == first
                    payload = {
                        "expected_revision": 1,
                        "reviewed_by": "test",
                        "reason": "测试输入范围和阶段匹配",
                        "rice_review": {"area_m2": 2000, "evidence": "合成测试数据"},
                        "stage_review": {
                            "code": "heading_flowering", "start_date": "2025-08-10",
                            "end_date": "2025-08-20", "evidence": "合成测试作物历",
                        },
                        "quota_review": {
                            "stage_code": "heading_flowering", "value_m3_per_mu": 12,
                            "basis": "net", "source": "合成测试定额",
                        },
                    }
                    second = client.patch(ROOT, json=payload)
                    assert second.status_code == 200
                    assert second.json()["reference_demand_m3"] == 36
                    assert client.patch(ROOT, json=payload).status_code == 409
                    payload["expected_revision"] = 2
                    payload["quota_review"]["value_m3_per_mu"] = 16
                    payload["reason"] = "测试定额修正后重算"
                    third = client.patch(ROOT, json=payload).json()
                    assert third["reference_demand_m3"] == 48
                    assert third["previous_revision"] == 2
                    history = client.get(f"{ROOT}/versions").json()
                    assert [item["revision"] for item in history] == [3, 2, 1]
                    assert history[1]["reference_demand_m3"] == 36
                    assert history[2]["reference_demand_m3"] is None
                    assert all(item["source"] == first["source"] for item in history)
                    assert cloud_reads == 1
            outer.rollback()
    finally:
        engine.dispose()


def test_live_cropland_uses_saved_crop_and_stage_without_carrying_manual_area(monkeypatch):
    engine = create_engine(URL)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                assert session.get(ResourceHeadRow, ("oge_assessment", "jiangxia-v3")) is None
                unit = {"unit_id": "JX1K_R07C05_SW"}
                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                monkeypatch.setattr(
                    oge_assessments, "database_session_factory", lambda: lambda: nullcontext(session)
                )
                monkeypatch.setattr(oge_assessments, "sleep", lambda _: None)
                monkeypatch.setattr(oge_assessments, "load_credentials", lambda: OgeLiveCredentials("app", "test"))
                monkeypatch.setattr(oge_assessments, "fetch_verified_batch", lambda: OgeVerifiedBatchStats(
                    **unit, positive_pixels=37, candidate_area_m2=3700, batch_task_name="old-batch",
                ))
                monkeypatch.setattr(oge_assessments, "submit_run", lambda _: ("job-test-cropland", None))
                monkeypatch.setattr(oge_assessments, "poll_run", lambda *_: OgeCandidateStats(
                    **unit, positive_pixels=42, candidate_area_m2=4200, candidate_type=CROPLAND_CANDIDATE,
                ))
                with TestClient(app) as client:
                    assert client.post(f"{ROOT}/import").status_code == 200
                    config = {
                        "expected_revision": 1, "reviewed_by": "test", "reason": "测试复算配置",
                        "crop_context": {"status": "rice", "evidence": "合成种植图覆盖测试范围"},
                        "rice_review": {"area_m2": 2000, "evidence": "合成旧版本面积修正"},
                        "stage_review": {
                            "code": "heading_flowering", "start_date": "2025-08-10",
                            "end_date": "2025-08-20", "evidence": "合成作物历",
                        },
                        "quota_review": {
                            "stage_code": "heading_flowering", "value_m3_per_mu": 12,
                            "basis": "net", "source": "合成阶段定额",
                        },
                    }
                    reviewed = client.patch(ROOT, json=config)
                    assert reviewed.status_code == 200
                    assert reviewed.json()["reference_demand_m3"] == 36
                    assert client.post(f"{ROOT}/runs", headers={
                        "Idempotency-Key": "test-cropland-review-01",
                    }).status_code == 202
                    live = client.get(ROOT).json()
                    assert live["revision"] == 3 and live["previous_revision"] == 2
                    assert live["source"]["process_id"] == "job-test-cropland"
                    assert live["crop_context"] == config["crop_context"]
                    assert live["rice_review"] is None
                    assert live["rice_area_basis"] == {"kind": "remote_cropland", "area_m2": 4200}
                    assert live["reference_demand_m3"] == 75.60 and live["pending"] == []
                    assert client.get(f"{ROOT}/versions").json()[1] == reviewed.json()
                    assert client.post(f"{ROOT}/import").json() == live
            transaction.rollback()
    finally:
        engine.dispose()


def test_legacy_snapshot_is_extended_once_using_the_same_cloud_batch(monkeypatch):
    engine = create_engine(URL)
    try:
        with engine.begin() as connection:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                if session.get(ResourceHeadRow, ("oge_assessment", "jiangxia-v3")) is not None:
                    pytest.skip("requires an isolated test database without a Jiangxia review")
                cloud_reads = 0

                def load_cloud():
                    nonlocal cloud_reads
                    cloud_reads += 1
                    return OgeVerifiedBatchStats(
                        unit_id="JX1K_R07C05_SW", positive_pixels=37,
                        candidate_area_m2=3700, batch_task_name="test-batch",
                    )

                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                monkeypatch.setattr(oge_assessments, "fetch_verified_batch", load_cloud)
                with TestClient(app) as client:
                    assert client.post(f"{ROOT}/import").status_code == 200
                    old = session.get(OgeAssessmentVersionRow, ("jiangxia-v3", 1))
                    old.snapshot = {k: v for k, v in old.snapshot.items() if k != "candidate_scenario"}
                    session.commit()
                    assert client.get(ROOT).json()["candidate_scenario"] is None
                    response = client.post(f"{ROOT}/import")
                    assert response.status_code == 200
                    updated = response.json()
                    assert updated["revision"] == 2 and updated["previous_revision"] == 1
                    assert updated["candidate_scenario"]["reference_demand_m3"] == 1803.75
                    assert updated["reference_demand_m3"] is None
                    assert client.post(f"{ROOT}/import").json() == updated
                    assert client.get(f"{ROOT}/versions").json()[1]["candidate_scenario"] is None
                    assert cloud_reads == 2
            connection.rollback()
    finally:
        engine.dispose()


def test_new_run_updates_same_assessment_and_failed_run_preserves_revision(monkeypatch):
    engine = create_engine(URL)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                if session.get(ResourceHeadRow, ("oge_assessment", "jiangxia-v3")) is not None:
                    pytest.skip("requires isolated test storage")
                unit = {"unit_id": "JX1K_R07C05_SW"}
                mock_calls = []
                app = create_app()
                app.dependency_overrides[get_database_session] = lambda: session
                monkeypatch.setattr(
                    oge_assessments, "database_session_factory", lambda: lambda: nullcontext(session)
                )
                monkeypatch.setattr(oge_assessments, "sleep", lambda _: None)
                monkeypatch.setattr(oge_assessments, "load_credentials", lambda: OgeLiveCredentials("app", "test"))
                monkeypatch.setattr(oge_assessments, "fetch_verified_batch", lambda: OgeVerifiedBatchStats(
                    **unit, positive_pixels=37, candidate_area_m2=3700, batch_task_name="old-batch",
                ))

                def submit(_):
                    mock_calls.append("submit")
                    return "job-test-new", None

                def poll(process, credentials):
                    mock_calls.append(process)
                    return (
                        None if mock_calls.count(process) < 2
                        else OgeCandidateStats(**unit, positive_pixels=42, candidate_area_m2=4200)
                    )

                monkeypatch.setattr(oge_assessments, "submit_run", submit)
                monkeypatch.setattr(oge_assessments, "poll_run", poll)
                with TestClient(app) as client:
                    old = client.post(f"{ROOT}/import").json()
                    key = {"Idempotency-Key": "test-live-operation-key-01"}
                    launch = client.post(f"{ROOT}/runs", headers=key)
                    assert launch.status_code == 202 and launch.json()["status"] == "queued"
                    latest = client.get(f"{ROOT}/runs/latest").json()["latest"]
                    assert latest["status"] == "succeeded" and latest["assessment_revision"] == 2
                    current = client.get(ROOT).json()
                    assert current["source"]["process_id"] == "job-test-new"
                    assert current["source"]["result_mode"] == "live_service"
                    assert current["candidate_scenario"]["reference_demand_m3"] == 2047.5
                    assert current["reference_demand_m3"] is None
                    assert client.post(f"{ROOT}/runs", headers=key).json() == latest
                    assert mock_calls == ["submit", "job-test-new", "job-test-new"]
                    assert client.get(f"{ROOT}/versions").json()[1] == old

                    def missing_output(*args):
                        raise OgeStatsError("OGE_LIVE_OUTPUT_NOT_STRUCTURED", "test")

                    monkeypatch.setattr(oge_assessments, "poll_run", missing_output)
                    client.post(f"{ROOT}/runs", headers={"Idempotency-Key": "test-live-operation-key-02"})
                    failed = client.get(f"{ROOT}/runs/latest").json()["latest"]
                    assert failed["status"] == "failed" and failed["assessment_revision"] is None
                    assert client.get(ROOT).json() == current
            transaction.rollback()
    finally:
        engine.dispose()
