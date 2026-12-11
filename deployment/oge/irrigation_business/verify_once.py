"""Submit/poll one business-only OGE verification; never read or rerun imagery."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from oge_main.infrastructure import oge_irrigation as business
from oge_main.infrastructure.oge_auth import load_server_credentials
from oge_main.infrastructure.oge_candidate_stats import OgeStatsError

ROOT = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["submit", "poll"])
    parser.add_argument("--request", type=Path, default=ROOT / "examples/oge-irrigation-v1/request.json")
    parser.add_argument("--record", type=Path, required=True)
    args = parser.parse_args()
    payload = json.loads(args.request.read_text())
    digest = business.request_digest(payload)
    source_hash = hashlib.sha256(Path(__file__).with_name(business.SERVICE_NAME + ".py").read_bytes()).hexdigest()

    def save(record):
        args.record.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.record.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(args.record)

    record = json.loads(args.record.read_text()) if args.record.exists() else None
    if record and record["request_sha256"] != digest:
        raise SystemExit("Record belongs to different parameters; left untouched")
    if record and record.get("status") == "succeeded":
        print(json.dumps({"status": "already_verified", "process_id": record["process_id"]}))
        return
    credentials = load_server_credentials()
    result = None
    if args.action == "submit" and record is None:
        publications = sorted((ROOT / "data/catalog").glob(business.SERVICE_NAME + "_service_publication_*.json"))
        if not publications:
            raise SystemExit("Publish and read back the reviewed script first")
        publication = json.loads(publications[-1].read_text())
        if not publication.get("readback_source_matches") or publication.get("source_sha256") != source_hash:
            raise SystemExit("Publication does not match the reviewed source")
        record = {"recorded_at": datetime.now(UTC).isoformat(), "service_name": business.SERVICE_NAME,
                  "source_sha256": source_hash, "request_sha256": digest, "request": payload,
                  "status": "submission_started", "remote_execution_verified": False,
                  "cloud_business_submissions": 1, "raster_submissions": 0}
        # Durable marker precedes POST; an ambiguous response is not submitted again.
        save(record)
        try:
            process_id, result = business.submit_run(credentials, payload)
        except OgeStatsError as error:
            record.update(status="submission_needs_review", error_code=error.code, error_message=str(error))
            save(record)
            raise SystemExit("Submission requires review; not automatically repeated: " + error.code) from None
        record.update(status="running", process_id=process_id)
        save(record)
    if record is None or not record.get("process_id"):
        raise SystemExit("No recorded job ID; no new submission made")
    if result is None:
        try:
            result = business.poll_run(record["process_id"], credentials, payload)
        except OgeStatsError as error:
            if error.code not in {"OGE_LIVE_POLL_UNAVAILABLE", "OGE_LIVE_HTTP", "OGE_LIVE_TLS_ERROR"}:
                record.update(status="failed", error_code=error.code, error_message=str(error))
                save(record)
            raise
    if result is not None:
        record.update(status="succeeded", remote_execution_verified=True, result=result.model_dump(mode="json"))
        save(record)
    print(json.dumps({"status": record["status"], "process_id": record["process_id"],
                      "raster_submissions": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
