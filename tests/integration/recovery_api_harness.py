"""Isolated restart-test API. Its fake OGE transport is never used by production."""
import json
import os
from pathlib import Path

import uvicorn

from oge_main.api.app import create_app
from oge_main.infrastructure import oge_yuelai as live
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError
from oge_main.infrastructure.oge_live_run import OgeLiveCredentials


def main():
    directory = Path(os.environ["OGE_RECOVERY_TEST_DIR"])
    fixture = Path(__file__).resolve().parents[2] / "data/quality/yuelai_oge_service_v5/oge-service-counts.geojson"
    stats = live._stat_record(json.loads(fixture.read_text()))

    def record(method, process_id=None):
        with (directory / "requests.jsonl").open("a") as stream:
            stream.write(json.dumps({"method": method, "process_id": process_id, "pid": os.getpid()}) + "\n")

    def submit(_credentials):
        record("POST")
        raise AssertionError("Restart recovery must not submit a job")

    def poll(process_id, _credentials):
        record("GET", process_id)
        if (directory / "disconnect").exists():
            raise OgeStatsError("OGE_LIVE_POLL_UNAVAILABLE", "controlled transport interruption")
        return stats if (directory / "ready").exists() else None

    live.load_credentials = lambda: OgeLiveCredentials("test", "test")
    live.submit_run = submit
    live.poll_run = poll
    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ["OGE_RECOVERY_TEST_PORT"]),
                log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
