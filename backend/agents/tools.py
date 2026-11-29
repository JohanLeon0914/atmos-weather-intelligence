import logging
import time
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agents.repository import ToolDataError, WeatherQueryRepository
from agents.schemas import CompareArgs, ConsultarClimaArgs, StatisticArgs
from agents.tool_results import ComparisonToolResult, HistoryToolResult, StatisticToolResult

logger = logging.getLogger(__name__)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ok", "no_data", "clarification_required", "error"]
    data: dict[str, Any] = Field(default_factory=dict)
    code: str | None = None
    message: str | None = None
    candidates: list[dict[str, str]] = Field(default_factory=list)


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    arguments: type[BaseModel]
    result: type[BaseModel]
    handler: Any

    def llm_schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.arguments.model_json_schema(),
            },
        }


class ToolRegistry:
    """Explicit server-side registry; callers cannot add or select arbitrary handlers."""

    def __init__(self, repository: WeatherQueryRepository | None = None):
        self.repository = repository or WeatherQueryRepository()
        self._tools = {
            "consultar_clima": ToolDefinition(
                "consultar_clima",
                "Read bounded persisted historical observations for one unambiguous city.",
                ConsultarClimaArgs,
                HistoryToolResult,
                self._history,
            ),
            "calcular_estadistica": ToolDefinition(
                "calcular_estadistica",
                "Calculate an average, minimum, or maximum from persisted observations.",
                StatisticArgs,
                StatisticToolResult,
                self._statistic,
            ),
            "comparar_ciudades": ToolDefinition(
                "comparar_ciudades",
                "Compare the same persisted metric and aggregation for two distinct cities.",
                CompareArgs,
                ComparisonToolResult,
                self._compare,
            ),
        }

    def definitions(self) -> list[dict]:
        return [tool.llm_schema() for tool in self._tools.values()]

    def execute(self, name: str, raw_arguments: dict) -> tuple[dict, dict, int]:
        started = time.monotonic()
        tool = self._tools.get(name)
        if tool is None:
            return (
                {},
                self._error("unknown_tool", "That tool is not available."),
                self._elapsed(started),
            )
        try:
            args = tool.arguments.model_validate(raw_arguments)
        except ValidationError:
            return (
                {},
                self._error("invalid_arguments", "The tool arguments were invalid."),
                self._elapsed(started),
            )
        try:
            result = tool.handler(args)
            payload = (
                ToolResult.model_validate(result)
                if result["status"] == "error"
                else ToolResult(
                    status=result["status"],
                    data=tool.result.model_validate(result).model_dump(mode="json"),
                )
            )
        except ToolDataError as exc:
            if exc.code == "ambiguous_city":
                payload = ToolResult(
                    status="clarification_required",
                    code=exc.code,
                    message="Several cities match. Ask the user to choose a canonical city.",
                    candidates=exc.candidates,
                )
            else:
                payload = ToolResult(
                    status="error",
                    code=exc.code,
                    message="The requested city could not be resolved.",
                )
        except Exception:
            # Never log arguments, exception text, provider responses, or message content.
            logger.warning("agent_tool_execution_failed", extra={"tool_name": name})
            payload = ToolResult(
                status="error",
                code="tool_unavailable",
                message="Weather data could not be queried.",
            )
        return (
            args.model_dump(mode="json", exclude_none=True),
            payload.model_dump(mode="json", exclude_none=True),
            self._elapsed(started),
        )

    def _history(self, args: ConsultarClimaArgs) -> dict:
        city = self.repository.resolve_city(
            city_id=args.city_id, city_name=args.city_name, country_code=args.country_code
        )
        if args.city_name and args.country_code is None:
            args.country_code = city.country_code
        return self.repository.history(
            city,
            start=args.from_timestamp,
            end=args.to_timestamp,
            limit=args.limit,
            order=args.order,
        )

    def _statistic(self, args: StatisticArgs) -> dict:
        city = self.repository.resolve_city(
            city_id=args.city_id, city_name=args.city_name, country_code=args.country_code
        )
        if args.city_name and args.country_code is None:
            args.country_code = city.country_code
        return self.repository.statistic(
            city,
            metric=args.metric,
            operation=args.operation,
            start=args.from_timestamp,
            end=args.to_timestamp,
        )

    def _compare(self, args: CompareArgs) -> dict:
        city_1 = self.repository.resolve_city(
            city_name=args.city_1, country_code=args.country_code_1
        )
        city_2 = self.repository.resolve_city(
            city_name=args.city_2, country_code=args.country_code_2
        )
        if city_1.id == city_2.id:
            return self._error("cities_must_differ", "Choose two distinct canonical cities.")
        args.country_code_1 = args.country_code_1 or city_1.country_code
        args.country_code_2 = args.country_code_2 or city_2.country_code
        return self.repository.compare(
            [city_1, city_2],
            metric=args.metric,
            operation=args.operation,
            start=args.from_timestamp,
            end=args.to_timestamp,
        )

    @staticmethod
    def _error(code: str, message: str) -> dict:
        return ToolResult(status="error", code=code, message=message).model_dump(
            mode="json", exclude_none=True
        )

    @staticmethod
    def _elapsed(started: float) -> int:
        return max(0, round((time.monotonic() - started) * 1000))
