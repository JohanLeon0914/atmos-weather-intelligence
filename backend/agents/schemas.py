from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


COUNTRY_CODE_DESCRIPTION = (
    "If the user specifies a country, use its two-letter code. Otherwise omit this "
    "argument and let the backend resolve the city from the catalog."
)


class CityArgs(ToolArgs):
    city_id: UUID | None = None
    city_name: str | None = Field(default=None, min_length=2, max_length=120)
    country_code: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        pattern=r"^[A-Za-z]{2}$",
        description=COUNTRY_CODE_DESCRIPTION,
    )

    @model_validator(mode="after")
    def exactly_one_city_reference(self):
        if bool(self.city_id) == bool(self.city_name):
            raise ValueError("Provide exactly one city_id or city_name.")
        if self.country_code and not self.city_name:
            raise ValueError("country_code requires city_name.")
        if self.country_code:
            self.country_code = self.country_code.upper()
        return self


class DateRangeArgs(ToolArgs):
    from_timestamp: datetime
    to_timestamp: datetime

    @model_validator(mode="after")
    def valid_bounded_range(self):
        if self.from_timestamp.tzinfo is None or self.to_timestamp.tzinfo is None:
            raise ValueError("Timestamps must include a timezone.")
        if self.from_timestamp > self.to_timestamp:
            raise ValueError("from_timestamp must not exceed to_timestamp.")
        if (self.to_timestamp - self.from_timestamp).total_seconds() > 31 * 86400:
            raise ValueError("Date ranges cannot exceed 31 days.")
        return self


class ConsultarClimaArgs(CityArgs):
    from_timestamp: datetime | None = None
    to_timestamp: datetime | None = None
    limit: int = Field(default=20, ge=1, le=100)
    order: Literal["asc", "desc"] = "desc"

    @model_validator(mode="after")
    def validate_optional_range(self):
        if (self.from_timestamp is None) != (self.to_timestamp is None):
            raise ValueError("Provide both timestamps or neither.")
        if self.from_timestamp and self.to_timestamp:
            if self.from_timestamp.tzinfo is None or self.to_timestamp.tzinfo is None:
                raise ValueError("Timestamps must include a timezone.")
            if self.from_timestamp > self.to_timestamp:
                raise ValueError("from_timestamp must not exceed to_timestamp.")
            if (self.to_timestamp - self.from_timestamp).total_seconds() > 31 * 86400:
                raise ValueError("Date ranges cannot exceed 31 days.")
        return self


class StatisticArgs(CityArgs, DateRangeArgs):
    metric: Literal["temperature_c", "humidity_percent", "wind_speed_mps"]
    operation: Literal["average", "minimum", "maximum"]


class CompareArgs(DateRangeArgs):
    city_1: str = Field(min_length=2, max_length=120)
    city_2: str = Field(min_length=2, max_length=120)
    country_code_1: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        pattern=r"^[A-Za-z]{2}$",
        description=COUNTRY_CODE_DESCRIPTION,
    )
    country_code_2: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        pattern=r"^[A-Za-z]{2}$",
        description=COUNTRY_CODE_DESCRIPTION,
    )
    metric: Literal["temperature_c", "humidity_percent", "wind_speed_mps"]
    operation: Literal["average", "minimum", "maximum"]

    @model_validator(mode="after")
    def validate_city_pair(self):
        if (
            self.city_1.casefold() == self.city_2.casefold()
            and self.country_code_1 == self.country_code_2
        ):
            raise ValueError("Comparison requires two distinct cities.")
        if self.country_code_1:
            self.country_code_1 = self.country_code_1.upper()
        if self.country_code_2:
            self.country_code_2 = self.country_code_2.upper()
        return self
