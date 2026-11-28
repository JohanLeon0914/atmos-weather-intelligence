from typing import Literal

from pydantic import BaseModel, ConfigDict


class ToolResultModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CityResult(ToolResultModel):
    city_id: str
    name: str
    country_code: str


class AppliedFilters(ToolResultModel):
    from_timestamp: str | None
    to_timestamp: str | None


class ObservationResult(ToolResultModel):
    observation_id: int
    timestamp: str
    temperature_c: str
    humidity_percent: int
    wind_speed_mps: str
    provider: str
    synthetic: bool


class HistoryEvidence(ToolResultModel):
    city_id: str
    observation_count: int
    observation_ids: list[int]
    provider: str
    synthetic: bool


class HistoryToolResult(ToolResultModel):
    status: Literal["ok", "no_data"]
    city: CityResult
    filters: AppliedFilters
    observation_count: int
    returned_count: int
    observations: list[ObservationResult]
    evidence: HistoryEvidence


class StatisticEvidence(ToolResultModel):
    city_id: str
    observation_count: int
    provider: str
    synthetic: bool
    observation_ids: list[int] | None = None
    observation_timestamp: str | None = None
    evidence_note: str | None = None


class StatisticToolResult(ToolResultModel):
    status: Literal["ok", "no_data"]
    city: CityResult
    metric: Literal["temperature_c", "humidity_percent", "wind_speed_mps"]
    operation: Literal["average", "minimum", "maximum"]
    value: str | None
    unit: str
    filters: AppliedFilters
    observation_count: int
    evidence: StatisticEvidence


class ComparisonEvidence(ToolResultModel):
    provider: str
    synthetic: bool
    observation_count: int


class ComparisonToolResult(ToolResultModel):
    status: Literal["ok", "no_data"]
    metric: Literal["temperature_c", "humidity_percent", "wind_speed_mps"]
    operation: Literal["average", "minimum", "maximum"]
    unit: str
    filters: AppliedFilters
    cities: list[StatisticToolResult]
    difference_city_1_minus_city_2: str | None
    coverage_note: str
    evidence: ComparisonEvidence
