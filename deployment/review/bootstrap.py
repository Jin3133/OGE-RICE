"""Migrate, then optionally seed verified history into a fresh review database."""
from __future__ import annotations

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import TypeAdapter
from sqlalchemy.dialects.postgresql import insert

from oge_main.api.dependencies import database_session_factory
from oge_main.application.oge_assessment import ASSESSMENT_ID, RESOURCE_TYPE, OgeAssessment
from oge_main.application.yuelai_assessment import (
    ASSESSMENT_ID as YUELAI_ASSESSMENT_ID,
)
from oge_main.application.yuelai_assessment import (
    RESOURCE_TYPE as YUELAI_RESOURCE_TYPE,
)
from oge_main.application.yuelai_assessment import (
    YuelaiAssessment,
)
from oge_main.infrastructure.database.models import OgeAssessmentVersionRow, ResourceHeadRow

ROOT = Path(__file__).resolve().parents[2]


def seed_verified_history() -> None:
    path = Path(__file__).with_name("jiangxia-verified-snapshots.json")
    versions = TypeAdapter(list[OgeAssessment]).validate_json(path.read_bytes())
    for n, snapshot in enumerate(versions, 1):
        if snapshot.revision != n or snapshot.previous_revision != (n - 1 or None):
            raise ValueError("Review seed revisions must form a contiguous history")
    head = versions[-1]
    with database_session_factory().begin() as session:
        created = session.scalar(
            insert(ResourceHeadRow)
            .values(resource_type=RESOURCE_TYPE, resource_id=ASSESSMENT_ID,
                    current_revision=head.revision, updated_at=head.updated_at)
            .on_conflict_do_nothing(index_elements=["resource_type", "resource_id"])
            .returning(ResourceHeadRow.current_revision)
        )
        if created is None:
            print("Kept the existing Jiangxia assessment unchanged.", flush=True)
            return
        session.add_all([OgeAssessmentVersionRow(
            assessment_id=ASSESSMENT_ID, revision=row.revision,
            snapshot=row.model_dump(mode="json"),
        ) for row in versions])
    print(f"Imported {len(versions)} verified historical revisions (no OGE execution).", flush=True)


def seed_yuelai_history() -> None:
    path = Path(__file__).with_name("yuelai-verified-snapshots.json")
    versions = sorted(TypeAdapter(list[YuelaiAssessment]).validate_json(path.read_bytes()),
                      key=lambda row: row.revision)
    if not versions:
        raise ValueError("Yuelai verified history is empty")
    for n, snapshot in enumerate(versions, 1):
        if (snapshot.assessment_id != YUELAI_ASSESSMENT_ID or snapshot.task is not None
                or snapshot.revision != n or snapshot.previous_revision != (n - 1 or None)):
            raise ValueError("Yuelai review seed must be contiguous global history")
    head = versions[-1]
    with database_session_factory().begin() as session:
        created = session.scalar(
            insert(ResourceHeadRow)
            .values(resource_type=YUELAI_RESOURCE_TYPE, resource_id=YUELAI_ASSESSMENT_ID,
                    current_revision=head.revision, updated_at=head.updated_at)
            .on_conflict_do_nothing(index_elements=["resource_type", "resource_id"])
            .returning(ResourceHeadRow.current_revision)
        )
        if created is None:
            print("Kept the existing Yuelai assessment unchanged.", flush=True)
            return
        session.add_all([OgeAssessmentVersionRow(
            assessment_id=YUELAI_ASSESSMENT_ID, revision=row.revision,
            snapshot=row.model_dump(mode="json"),
        ) for row in versions])
    print(f"Imported {len(versions)} verified Yuelai revisions (no OGE execution).", flush=True)


def main() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    if os.getenv("OGE_REVIEW_SEED", "0") == "1":
        seed_verified_history()
        seed_yuelai_history()
        from tools.seed_yuelai_reference_area import main as register_yuelai_boundary
        register_yuelai_boundary()


if __name__ == "__main__":
    main()
