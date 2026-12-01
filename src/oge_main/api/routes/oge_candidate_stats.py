"""Expose the fixed Jiangxia V3 cloud statistics run to business clients."""

from typing import Annotated

from fastapi import APIRouter, Header

from oge_main.api.errors import ApiProblem
from oge_main.infrastructure.oge_candidate_stats import (
    OgeCandidateStats,
    OgeStatsError,
    OgeVerifiedBatchStats,
    fetch_jiangxia_stats,
    fetch_verified_batch,
)

router = APIRouter(prefix="/oge/candidate-stats", tags=["oge-candidate-stats"])


@router.get("/jiangxia/verified-batch", response_model=OgeVerifiedBatchStats)
def get_jiangxia_verified_batch() -> OgeVerifiedBatchStats:
    """Get an existing OGE-computed result; does not start a new analysis."""
    try:
        return fetch_verified_batch()
    except OgeStatsError as error:
        raise ApiProblem(error.status, error.code, str(error)) from error


@router.post("/jiangxia", response_model=OgeCandidateStats)
def run_jiangxia_stats(
    authorization: Annotated[str | None, Header()] = None,
) -> OgeCandidateStats:
    try:
        return fetch_jiangxia_stats(authorization)
    except OgeStatsError as error:
        raise ApiProblem(error.status, error.code, str(error)) from error
