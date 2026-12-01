"""Versioned, source-backed irrigation quotas. Seasonal values never match stage queries."""

from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

QuotaScope = Literal["seasonal", "stage"]
RiceSeason = Literal["early_rice", "middle_rice", "late_rice", "single_season_rice", "unspecified"]


class QuotaQueryError(ValueError):
    pass


class ResourceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QuotaStandard(ResourceModel):
    id: str
    province_code: str = Field(pattern=r"^\d{2}$")
    reference: str
    publisher: str
    effective_from: date
    effective_to: date | None = None
    source_url: AnyHttpUrl
    status: Literal["verified_rows", "pending_extraction"]

    def applies(self, analysis_date: date) -> bool:
        return self.effective_from <= analysis_date and (
            self.effective_to is None or analysis_date <= self.effective_to
        )


class QuotaEntry(ResourceModel):
    id: str
    standard_id: str
    zone_code: str
    zone_name: str
    crop: Literal["rice"]
    season: RiceSeason
    scope: QuotaScope
    stage_code: str | None = None
    basis: Literal["net", "gross", "unspecified"]
    level: str
    method: str
    assurance_pct: int = Field(gt=0, le=100)
    original_unit: Literal["m3/mu", "m3/hm2"]
    original_value: Decimal = Field(ge=0, allow_inf_nan=False)
    source_locator: str
    included_period: str

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.scope == "stage") != (self.stage_code is not None):
            raise ValueError("only a stage quota can have a stage code, which it must supply")
        return self


class QuotaRecord(QuotaEntry):
    standard: QuotaStandard
    value_m3_per_mu: float


class QuotaCatalog(ResourceModel):
    version: str
    standards: tuple[QuotaStandard, ...]
    entries: tuple[QuotaEntry, ...]

    @model_validator(mode="after")
    def verify_records(self):
        standards = {item.id: item for item in self.standards}
        if len(standards) != len(self.standards) or len({e.id for e in self.entries}) != len(self.entries):
            raise ValueError("duplicate irrigation quota ID")
        if any(e.standard_id not in standards or standards[e.standard_id].status != "verified_rows"
               for e in self.entries):
            raise ValueError("quota must point to a source with verified numeric rows")
        return self


class QuotaLookup(ResourceModel):
    catalog_version: str
    standards: list[QuotaStandard]
    records: list[QuotaRecord]


@lru_cache(maxsize=1)
def load_quota_catalog() -> QuotaCatalog:
    path = Path(__file__).resolve().parents[3] / "data/reference/agronomy/rice-irrigation-quotas-v1.json"
    return QuotaCatalog.model_validate_json(path.read_text(encoding="utf-8"))


def lookup_quotas(
    *, province_code: str, analysis_date: date, scope: QuotaScope = "seasonal",
    zone_code: str | None = None, season: RiceSeason | None = None,
    stage_code: str | None = None, method: str | None = None, assurance_pct: int | None = None,
) -> QuotaLookup:
    if (scope == "stage") != (stage_code is not None):
        raise QuotaQueryError("阶段查询须指定生育阶段；整季查询不带阶段")
    catalog = load_quota_catalog()
    active = {s.id: s for s in catalog.standards
              if s.province_code == province_code and s.applies(analysis_date)}
    records = []
    for entry in catalog.entries:
        if entry.standard_id not in active or entry.scope != scope or entry.stage_code != stage_code:
            continue
        if any(given is not None and given != actual for given, actual in (
            (zone_code, entry.zone_code), (season, entry.season),
            (method, entry.method), (assurance_pct, entry.assurance_pct),
        )):
            continue
        factor = 15 if entry.original_unit == "m3/hm2" else 1
        records.append(QuotaRecord(
            **entry.model_dump(), standard=active[entry.standard_id],
            value_m3_per_mu=float(entry.original_value / factor),
        ))
    return QuotaLookup(catalog_version=catalog.version, standards=list(active.values()), records=records)
