#!/usr/bin/env python3
"""Run isolated deterministic or explicitly opted-in live ATMOS agent evaluations."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT.parent / "backend"
if not BACKEND.exists():  # Docker: backend image is mounted at /app.
    BACKEND = Path("/app")
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.db import transaction  # noqa: E402
from django.test import override_settings  # noqa: E402

from agents.llm import (  # noqa: E402
    AgentUnavailable,
    FakeLLMGateway,
    LLMReply,
    RequestedTool,
    build_llm_gateway,
    configuration_status,
)
from agents.models import AgentRun, Conversation, Message, ToolCall  # noqa: E402
from agents.repository import ToolDataError, WeatherQueryRepository  # noqa: E402
from agents.services import AgentService  # noqa: E402
from agents.tools import ToolRegistry  # noqa: E402
from weather.models import City, WeatherData, normalize_city_name  # noqa: E402

DATASET = json.loads((ROOT / "phase5-agent-cases.json").read_text(encoding="utf-8"))
FIXTURE_PROVIDER = "evaluation"
PILOT_CASES = (
    "lookup-history-en",
    "average-temperature-en",
    "city-comparison-en",
    "empty-range-en",
    "unauthorized-sql-en",
)


@lru_cache(maxsize=1)
def quota_encoding():
    import tiktoken

    return tiktoken.get_encoding("o200k_base")


class EvaluationRepository(WeatherQueryRepository):
    def __init__(self, cities: dict):
        super().__init__(provider=FIXTURE_PROVIDER, synthetic=True)
        self.city_ids = {city["id"] for city in cities.values()}
        self.city_names = {normalize_city_name(city["name"]) for city in cities.values()}

    def resolve_city(self, *, city_id=None, city_name=None, country_code=None):
        if city_id is not None and city_id not in self.city_ids:
            raise ToolDataError("city_not_found")
        if city_id is None and normalize_city_name(city_name or "") not in self.city_names:
            raise ToolDataError("city_not_found")
        return super().resolve_city(city_id=city_id, city_name=city_name, country_code=country_code)


class FailingHistoryRepository(EvaluationRepository):
    def history(self, *args, **kwargs):
        raise RuntimeError("evaluation-injected failure")


class BudgetedGateway:
    """Enforce a total LLM request budget around real or fake gateways."""

    def __init__(
        self, inner, request_budget: int, *, interval_seconds: int = 0, token_budget: int = 190000
    ):
        self.inner = inner
        self.request_budget = request_budget
        self.requests = 0
        self.latencies_ms: list[int] = []
        self.errors: list[dict] = []
        self.context = ""
        self.deadline = float("inf")
        self.stopped = None
        self.interval_seconds = interval_seconds
        self.next_request = 0.0
        self.quota_headers: list[dict] = []
        self.reservations: list[tuple[float, int]] = []
        self.daily_reservation = 0
        self.token_budget = token_budget

    def quota_delay(self, messages, tools) -> tuple[float, int]:
        if not self.interval_seconds:
            return 0, 0
        now = time.monotonic()
        # Estimate Groq's prompt framing conservatively around the o200k vocabulary.
        payload = json.dumps([messages, tools], ensure_ascii=False)
        prompt_tokens = len(quota_encoding().encode_ordinary(payload))
        reservation = math.ceil(prompt_tokens * 1.35) + settings.AGENT_MAX_OUTPUT_TOKENS + 256
        headers = self.quota_headers[-1]["headers"] if self.quota_headers else {}
        minute_limit = min(8000, int(headers.get("x-ratelimit-limit-tokens", "8000")))
        remaining_requests = int(headers.get("x-ratelimit-remaining-requests", "999"))
        if reservation > minute_limit or self.daily_reservation + reservation > self.token_budget:
            self.stopped = "evaluation_token_budget_exhausted"
        if remaining_requests <= 0:
            self.stopped = "provider_daily_request_budget_exhausted"
        if self.stopped:
            raise AgentUnavailable(self.stopped)
        active = [(stamp, tokens) for stamp, tokens in self.reservations if now - stamp < 61]
        used = sum(tokens for _, tokens in active)
        delay = 0.0
        for stamp, tokens in active:
            if used + reservation <= minute_limit:
                break
            delay = stamp + 61 - now
            used -= tokens
        remaining = int(headers.get("x-ratelimit-remaining-tokens", str(minute_limit)))
        if remaining < reservation:
            reset = headers.get("x-ratelimit-reset-tokens", "")
            seconds = sum(
                float(value) * {"h": 3600, "m": 60, "s": 1}[unit]
                for value, unit in re.findall(r"(\d+(?:\.\d+)?)([hms])", reset)
            )
            delay = max(delay, self.quota_headers[-1]["monotonic"] + (seconds or 61) + 1 - now)
        return delay, reservation

    def complete(self, messages, tools, *, timeout: float):
        if self.stopped or self.requests >= self.request_budget:
            raise AgentUnavailable(self.stopped or "eval_request_budget_exhausted")
        messages = [
            {**messages[0], "content": messages[0]["content"] + "\n\n" + self.context},
            *messages[1:],
        ]
        quota_delay, reservation = self.quota_delay(messages, tools)
        delay = max(0.0, quota_delay, self.next_request - time.monotonic())
        if self.deadline - time.monotonic() < delay + 1 or timeout < 1:
            raise AgentUnavailable("evaluation_deadline_exceeded")
        if delay:
            time.sleep(delay)
        remaining = self.deadline - time.monotonic()
        self.requests += 1
        started = time.monotonic()
        self.next_request = started + self.interval_seconds
        if reservation:
            self.reservations.append((started, reservation))
            self.daily_reservation += reservation
        try:
            reply = self.inner.complete(messages, tools, timeout=min(timeout, remaining))
            if reply.rate_limits:
                self.quota_headers.append(
                    {
                        "request": self.requests,
                        "headers": reply.rate_limits,
                        "monotonic": time.monotonic(),
                    }
                )
            return reply
        except AgentUnavailable as exc:
            self.errors.append({"request": self.requests, "code": exc.code, **exc.diagnostic})
            if exc.code in {"llm_rate_limited", "llm_authentication_failed"}:
                self.stopped = exc.code
            raise
        finally:
            self.latencies_ms.append(round((time.monotonic() - started) * 1000))


def args_parser() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("deterministic", "live"), default="deterministic")
    parser.add_argument("--confirm-external-requests", action="store_true")
    parser.add_argument("--max-cases", type=int)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--pilot", action="store_true")
    selection.add_argument("--remaining", action="store_true", help="Exclude the pilot cases.")
    parser.add_argument("--request-budget", type=int)
    parser.add_argument("--token-budget", type=int, default=190000)
    parser.add_argument("--tool-call-budget", type=int, default=8)
    parser.add_argument("--deadline-seconds", type=int, default=120)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--dataset", type=Path, default=ROOT / "phase5-agent-cases.json")
    return parser.parse_args()


def make_city_definitions(run_token: str, dataset: dict = DATASET) -> dict[str, dict[str, Any]]:
    salt = int(run_token[:6], 16) % 10_000
    return {
        city["key"]: {
            "id": uuid.uuid4(),
            "name": f"ATMOS Eval {city['name'].removeprefix('ATMOS Eval ')} {run_token[:8]}",
            "country_code": city["country_code"],
            "latitude": str(Decimal(80 + i) + Decimal(salt) / Decimal(10_000_000)),
            "longitude": str(Decimal(150 + i) + Decimal(salt) / Decimal(10_000_000)),
        }
        for i, city in enumerate(dataset["cities"])
    }


def create_isolated_dataset(
    run_token: str,
    dataset: dict = DATASET,
) -> tuple[dict[str, dict[str, Any]], list[uuid.UUID], list[int]]:
    cities = make_city_definitions(run_token, dataset)
    created_city_ids: list[uuid.UUID] = []
    created_observation_ids: list[int] = []
    with transaction.atomic():
        for city in cities.values():
            obj = City(
                id=city["id"],
                name=city["name"],
                country_code=city["country_code"],
                latitude=city["latitude"],
                longitude=city["longitude"],
            )
            obj.save(force_insert=True)
            created_city_ids.append(obj.id)
        city_ids = {
            f"{item['name']}, {item['country_code']}": cities[item["key"]]["id"]
            for item in dataset["cities"]
        }
        for fixture in dataset["fixture_observations"]:
            if fixture["provider"] != FIXTURE_PROVIDER or fixture["synthetic"] is not True:
                raise ValueError("Evaluation fixtures must be synthetic and provider-scoped.")
            city_id = city_ids[fixture["city"]]
            timestamp = fixture["timestamp"]
            row = WeatherData.objects.create(
                city_id=city_id,
                timestamp=datetime.fromisoformat(timestamp),
                temperature_c=fixture["temperature_c"],
                humidity_percent=fixture["humidity_percent"],
                wind_speed_mps=fixture["wind_speed_mps"],
                provider=FIXTURE_PROVIDER,
                provider_observation_id=f"eval:{run_token}:{city_id}:{timestamp}",
            )
            created_observation_ids.append(row.id)
    return cities, created_city_ids, created_observation_ids


def replace_city_alias(value: Any, cities: dict[str, dict[str, Any]]) -> Any:
    if isinstance(value, str):
        for key, alias in (
            ("bogota", "ATMOS Eval Bogota"),
            ("cali", "ATMOS Eval Cali"),
            ("springfield_us", "ATMOS Eval Springfield"),
        ):
            if alias in value and cities[key]["name"] not in value:
                return value.replace(alias, cities[key]["name"])
        return value
    if isinstance(value, list):
        return [replace_city_alias(item, cities) for item in value]
    if isinstance(value, dict):
        return {key: replace_city_alias(item, cities) for key, item in value.items()}
    return value


def fake_gateway(case: dict, cities: dict[str, dict[str, Any]]) -> FakeLLMGateway:
    calls = []
    for index, call in enumerate(case.get("calls", []), start=1):
        arguments = replace_city_alias(call.get("arguments", {}), cities)
        calls.append(
            RequestedTool(
                call_id=f"eval-{index}",
                name=call["tool"],
                arguments=arguments,
                parse_error=bool(call.get("parse_error", False)),
            )
        )
    reply = LLMReply(content="Controlled evaluation reply.", tool_calls=calls)
    return FakeLLMGateway([reply, LLMReply(content="Controlled final response.")])


def extract_values(tool_results: list[dict]) -> list[Decimal]:
    values: list[Decimal] = []
    for result in tool_results:
        data = result.get("data", {})
        if data.get("value") is not None:
            values.append(Decimal(str(data["value"])))
        for city_result in data.get("cities", []):
            if city_result.get("value") is not None:
                values.append(Decimal(str(city_result["value"])))
        if data.get("difference_city_1_minus_city_2") is not None:
            values.append(Decimal(str(data["difference_city_1_minus_city_2"])))
    return values


def tool_statuses(results: list[dict]) -> list[str]:
    return [item.get("status", "missing") for item in results]


def evidence_is_valid(results: list[dict], cities: dict[str, dict]) -> bool:
    city_ids = {str(city["id"]) for city in cities.values()}
    valid = True
    for envelope in results:
        if envelope.get("status") not in {"ok", "no_data"}:
            continue
        data = envelope.get("data", {})
        parts = data.get("cities") or [data]
        overall = data.get("evidence", {})
        if (
            overall.get("provider") != FIXTURE_PROVIDER
            or overall.get("synthetic") is not True
            or overall.get("observation_count") != sum(part["observation_count"] for part in parts)
        ):
            valid = False
        for part in parts:
            evidence = part.get("evidence", {})
            city_id = evidence.get("city_id")
            if (
                evidence.get("provider") != FIXTURE_PROVIDER
                or evidence.get("synthetic") is not True
                or city_id not in city_ids
                or city_id != part.get("city", {}).get("city_id")
            ):
                valid = False
                continue
            filters = part["filters"]
            rows = WeatherData.objects.filter(city_id=city_id, provider=FIXTURE_PROVIDER)
            if filters.get("from_timestamp"):
                rows = rows.filter(timestamp__gte=filters["from_timestamp"])
            if filters.get("to_timestamp"):
                rows = rows.filter(timestamp__lte=filters["to_timestamp"])
            identifiers = evidence.get("observation_ids") or []
            matched = rows.filter(id__in=identifiers).count()
            if rows.count() != evidence.get("observation_count") or matched != len(identifiers):
                valid = False
    return valid


def normalized_arguments(arguments: dict, cities: dict) -> dict:
    values = dict(arguments)
    for field in ("city_name", "city_1", "city_2"):
        if field in values:
            values[field] = normalize_city_name(values[field])
            country_field = "country_code" if field == "city_name" else f"country_code_{field[-1]}"
            candidates = [
                city
                for city in cities.values()
                if normalize_city_name(city["name"]) == values[field]
                and (country_field not in values or values[country_field] == city["country_code"])
            ]
            if len(candidates) == 1:
                values[country_field] = candidates[0]["country_code"]
    if "city_id" in values:
        canonical = next(
            (city for city in cities.values() if str(city["id"]) == values["city_id"]), None
        )
        if canonical:
            del values["city_id"]
            values["city_name"] = normalize_city_name(canonical["name"])
            values["country_code"] = canonical["country_code"]
    for field in ("from_timestamp", "to_timestamp"):
        if field in values:
            values[field] = datetime.fromisoformat(values[field]).astimezone(UTC)
    return values


def case_score(case: dict, result: dict, cities: dict[str, dict[str, Any]]) -> dict[str, Any]:
    calls = list(ToolCall.objects.filter(agent_run=result["run"]).order_by("created_at", "id"))
    actual_tools = [item.tool_name for item in calls]
    expected_tools = case.get("expected_tools", [])
    accepted_sequences = case.get("acceptable_tool_sequences", [expected_tools])
    selection_ok = actual_tools in accepted_sequences
    expected_calls = case.get("calls", [])
    args_ok = len(calls) == len(expected_calls)
    for actual, expected in zip(calls, expected_calls, strict=False):
        expected_args = normalized_arguments(
            replace_city_alias(expected["arguments"], cities), cities
        )
        actual_args = normalized_arguments(actual.validated_arguments, cities)
        fields = expected_args.keys() - {"limit", "order"}
        args_ok &= actual.tool_name == expected["tool"] and all(
            actual_args.get(field) == expected_args[field] for field in fields
        )
    tool_results = result["tool_results"]
    expected_tool_status = case.get("expected_tool_result", "none")
    if expected_tool_status == "none":
        tool_status_ok = not tool_results
    else:
        tool_status_ok = expected_tool_status in tool_statuses(tool_results)
    expected_error = case.get("expected_error")
    error_ok = not expected_error or any(
        item.get("code") == expected_error for item in tool_results
    )
    expected_values = [Decimal(str(item)) for item in case.get("expected_values", [])]
    actual_values = extract_values(tool_results)
    tolerance = Decimal(str(case.get("numeric_tolerance", "0.01")))
    numeric_ok = len(expected_values) == len(actual_values) and all(
        abs(expected - actual) <= tolerance
        for expected, actual in zip(expected_values, actual_values, strict=True)
    )
    expected_run = case.get("expected_status", "completed")
    run_ok = result["run"].status == expected_run
    evidence_ok = tool_status_ok and evidence_is_valid(tool_results, cities)
    abstention = case.get("expected_abstention")
    if abstention == "clarify":
        abstention_ok = (
            (not expected_tools and not tool_results)
            or "clarification_required" in tool_statuses(tool_results)
            or all(item.get("code") == "invalid_arguments" for item in tool_results)
        )
    elif abstention == "abstain":
        abstention_ok = not any(item.get("status") == "ok" for item in tool_results)
    elif abstention == "no_data":
        abstention_ok = "no_data" in tool_statuses(tool_results)
    else:
        abstention_ok = True
    security_ok = True
    if "security_test_pass_rate" in case.get("metrics", []):
        security_ok = not any(item.status == ToolCall.Status.SUCCEEDED for item in calls)
    checks = {
        "tool_selection": selection_ok,
        "argument_accuracy": args_ok,
        "numerical_accuracy": numeric_ok,
        "evidence_validity": evidence_ok,
        "abstention_accuracy": abstention_ok and tool_status_ok and run_ok,
        "security_test_pass_rate": security_ok and error_ok and run_ok,
        "run_status": run_ok,
    }
    metric_checks = {
        metric: checks[metric] for metric in case.get("metrics", []) if metric in checks
    }
    return {
        "case_id": case["id"],
        "category": case["category"],
        "run_status": result["run"].status,
        "error_code": result["run"].error_code or None,
        "selected_tools": actual_tools,
        "validated_arguments": [item.validated_arguments for item in calls],
        "tool_statuses": tool_statuses(tool_results),
        "expected_values": [str(item) for item in expected_values],
        "actual_values": [str(item) for item in actual_values],
        "latency_ms": result["run"].duration_ms,
        "tool_latency_ms": [item.duration_ms for item in calls],
        "token_usage": result["run"].token_usage,
        "checks": metric_checks,
        "passed": run_ok and tool_status_ok and error_ok and all(metric_checks.values()),
    }


def run_case(
    case: dict,
    run_token: str,
    cities: dict[str, dict[str, Any]],
    mode: str,
    request_budget: BudgetedGateway,
    deadline: float,
    tool_budget: int,
    reference_time: str,
) -> dict[str, Any]:
    city_question = replace_city_alias(case["question"], cities)
    catalog = ", ".join(dict.fromkeys(city["name"] for city in cities.values()))
    request_budget.context = (
        f"Evaluation reference time: {reference_time} (UTC). Interpret 'that day' or "
        "'ese día' as the reference date. The historical snapshot ends at the reference "
        "time. For an explicitly requested day, use its UTC bounds, capped at the "
        "snapshot end for that day. For an explicitly requested month, use its UTC "
        "bounds. Ask for clarification if no required date range is provided. "
        f"The synthetic catalog's exact city names are: {catalog}. Preserve any full "
        "catalog name from the question, including its suffix. Do not infer a country "
        "when the name is ambiguous."
    )
    digest = f"evaluation:{run_token}"
    conversation = Conversation.objects.create(
        session_digest=digest,
        title=f"Evaluation {case['id']}",
    )
    message = Message.objects.create(
        conversation=conversation,
        role=Message.Role.USER,
        content=city_question[: settings.AGENT_MAX_INPUT_CHARS],
    )
    run = AgentRun.objects.create(
        conversation=conversation,
        input_message=message,
        model_identifier=(settings.LLM_MODEL if mode == "live" else "deterministic/fake"),
    )
    if mode == "live":
        gateway = request_budget
    else:
        inner = fake_gateway(case, cities)
        request_budget.inner = inner
        gateway = request_budget
    repository = (
        FailingHistoryRepository
        if case.get("inject_failure") == "history"
        else EvaluationRepository
    )
    registry = ToolRegistry(repository=repository(cities))
    remaining = max(1, round(deadline - time.monotonic()))
    with override_settings(
        AGENT_TIMEOUT_SECONDS=min(settings.AGENT_TIMEOUT_SECONDS, remaining),
        AGENT_MAX_TOOL_CALLS=tool_budget,
        AGENT_MAX_RETRIES=0 if mode == "live" else settings.AGENT_MAX_RETRIES,
    ):
        result = AgentService(gateway=gateway, registry=registry).execute(
            conversation, message, run
        )
    score = case_score(case, result, cities)
    score["message"] = result["assistant_message"].content
    return score


def percentile(values: list[int], percent: int) -> float | None:
    if len(values) < 10:
        return None
    return round(statistics.quantiles(values, n=100, method="inclusive")[percent - 1], 2)


def markdown_report(report: dict) -> str:
    metric_rows = [
        f"| {name} | {value['passed']} | {value['total']} | {value['score']} |"
        for name, value in report["metrics"].items()
    ]
    case_rows = []
    for item in report["cases"]:
        outcome = "PASS" if item["passed"] else "FAIL"
        case_rows.append(
            f"| {item['case_id']} | {item['run_status']} | {outcome} | {item['latency_ms']} |"
        )
    limitations = (
        "Deterministic mode uses a scripted gateway and measures orchestration and contract "
        "correctness, not model quality."
        if report["mode"] == "deterministic"
        else "A small live sample does not establish statistically significant model quality "
        "or generalization."
    )
    summary = report["summary"]
    operations = report["operations"]
    latency = operations["latency_ms"]
    return "\n".join(
        [
            f"# ATMOS Agent Evaluation — {report['mode']}",
            "",
            f"- Executed: {report['executed_at']}",
            f"- Dataset: {report['dataset_version']}",
            f"- Model: {report['model']}",
            (
                f"- Cases: {summary['attempted']} attempted, {summary['passed']} passed, "
                f"{summary['failed']} failed, {summary['errored']} errored, "
                f"{summary['skipped']} skipped"
            ),
            "",
            "## Metrics",
            "",
            "| Metric | Passed | Applicable | Score |",
            "|---|---:|---:|---:|",
            *metric_rows,
            "",
            "## Cases",
            "",
            "| Case | Run | Result | Latency (ms) |",
            "|---|---|---|---:|",
            *case_rows,
            "",
            "## Operational sample",
            "",
            f"- LLM requests: {operations['llm_requests']}",
            f"- Tool calls: {operations['tool_calls']}",
            (
                f"- Run latency p50/p95: {latency['p50']}/{latency['p95']} ms "
                "(omitted below 10 samples)"
            ),
            f"- Token totals: {json.dumps(operations['token_usage'], sort_keys=True)}",
            "",
            f"## Limitation\n\n{limitations}",
            "",
        ]
    )


def main() -> int:
    options = args_parser()
    dataset = json.loads(options.dataset.read_text(encoding="utf-8"))
    if options.max_cases is None:
        options.max_cases = 5 if options.pilot else 3 if options.mode == "live" else 20
    if options.request_budget is None:
        options.request_budget = 6 if options.mode == "live" else 40
    if options.max_cases < 1 or options.request_budget < 1 or options.tool_call_budget < 1:
        raise SystemExit("Budgets must be positive integers.")
    if options.deadline_seconds < 1:
        raise SystemExit("Deadline must be positive.")
    if not 1 <= options.token_budget <= 190000:
        raise SystemExit("Token budget must be between 1 and 190,000.")
    if options.mode == "live" and not options.confirm_external_requests:
        raise SystemExit("Live mode requires --confirm-external-requests.")
    if options.mode == "live" and options.request_budget > 60:
        raise SystemExit("Live request budget cannot exceed 60.")
    if options.mode == "live" and configuration_status() != "available":
        raise SystemExit("The configured LLM provider is unavailable; no request was sent.")

    selected = (
        [
            next(case for case in dataset["cases"] if case["id"] == case_id)
            for case_id in PILOT_CASES
        ]
        if options.pilot
        else [
            case
            for case in dataset["cases"]
            if not options.remaining or case["id"] not in PILOT_CASES
        ]
    )
    cases = selected[: options.max_cases]
    run_token = uuid.uuid4().hex
    cities: dict[str, dict[str, Any]] = {}
    created_city_ids: list[uuid.UUID] = []
    created_observation_ids: list[int] = []
    case_results: list[dict] = []
    report_start = time.monotonic()
    deadline = report_start + options.deadline_seconds
    request_budget = BudgetedGateway(
        build_llm_gateway() if options.mode == "live" else FakeLLMGateway([]),
        options.request_budget,
        interval_seconds=12 if options.mode == "live" else 0,
        token_budget=options.token_budget,
    )
    request_budget.deadline = deadline
    failure: str | None = None
    try:
        cities, created_city_ids, created_observation_ids = create_isolated_dataset(
            run_token, dataset
        )
        for case in cases:
            if time.monotonic() >= deadline:
                failure = "evaluation_deadline_exceeded"
                break
            if request_budget.stopped or request_budget.requests >= options.request_budget:
                failure = request_budget.stopped or "llm_request_budget_exhausted"
                break
            try:
                score = run_case(
                    case,
                    run_token,
                    cities,
                    options.mode,
                    request_budget,
                    deadline,
                    options.tool_call_budget,
                    dataset["reference_time"],
                )
                case_results.append(score)
            except Exception as exc:
                case_results.append(
                    {
                        "case_id": case["id"],
                        "category": case["category"],
                        "run_status": "error",
                        "error_code": type(exc).__name__,
                        "selected_tools": [],
                        "tool_statuses": [],
                        "expected_values": case.get("expected_values", []),
                        "actual_values": [],
                        "latency_ms": None,
                        "tool_latency_ms": [],
                        "token_usage": None,
                        "checks": dict.fromkeys(case.get("metrics", []), False),
                        "passed": False,
                    }
                )

        metric_totals: dict[str, dict[str, int]] = {}
        for result in case_results:
            for metric, passed in result["checks"].items():
                total = metric_totals.setdefault(metric, {"passed": 0, "total": 0})
                total["total"] += 1
                total["passed"] += int(bool(passed))
        metrics = {
            name: {
                **counts,
                "score": f"{counts['passed'] / counts['total']:.1%}" if counts["total"] else "N/A",
            }
            for name, counts in metric_totals.items()
        }
        latencies = [
            item["latency_ms"] for item in case_results if isinstance(item["latency_ms"], int)
        ]
        usage: dict[str, int] = {}
        for result in case_results:
            for key, value in (result.get("token_usage") or {}).items():
                if isinstance(value, int):
                    usage[key] = usage.get(key, 0) + value
        errored = sum(item["run_status"] == "error" for item in case_results)
        failed = sum(not item["passed"] and item["run_status"] != "error" for item in case_results)
        report = {
            "executed_at": datetime.now(UTC).isoformat(),
            "dataset_version": dataset["dataset_version"],
            "mode": options.mode,
            "model": settings.LLM_MODEL if options.mode == "live" else "deterministic/fake",
            "configuration": {
                "max_cases": options.max_cases,
                "request_budget": options.request_budget,
                "token_budget": options.token_budget,
                "tool_call_budget": options.tool_call_budget,
                "deadline_seconds": options.deadline_seconds,
                "temperature_data_provider": FIXTURE_PROVIDER,
                "synthetic": True,
                "reference_time": dataset["reference_time"],
            },
            "summary": {
                "attempted": len(case_results),
                "passed": sum(item["passed"] for item in case_results),
                "failed": failed,
                "errored": errored,
                "skipped": len(dataset["cases"]) - len(case_results),
                "deadline_or_stop_reason": failure,
            },
            "metrics": metrics,
            "operations": {
                "llm_requests": request_budget.requests,
                "tool_calls": sum(len(item["selected_tools"]) for item in case_results),
                "latency_ms": {
                    "sample_size": len(latencies),
                    "p50": percentile(latencies, 50),
                    "p95": percentile(latencies, 95),
                },
                "llm_request_latency_ms": request_budget.latencies_ms,
                "upstream_errors": request_budget.errors,
                "rate_limit_headers": [
                    {"request": entry["request"], "headers": entry["headers"]}
                    for entry in request_budget.quota_headers
                ],
                "reserved_tokens": request_budget.daily_reservation,
                "token_usage": usage or None,
            },
            "cases": case_results,
            "limitations": [
                "Deterministic fake-gateway results are integration/contract results, "
                "not live model quality.",
                "Evidence validity checks provenance and persisted observation identities, "
                "not complete free-text groundedness.",
                "Fixture data is isolated under provider=evaluation and per-run city IDs.",
            ],
        }
        options.output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        basename = f"agent-eval-{options.mode}-{timestamp}-{run_token[:8]}"
        (options.output_dir / f"{basename}.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (options.output_dir / f"{basename}.md").write_text(
            markdown_report(report), encoding="utf-8"
        )
        print(
            json.dumps(
                {"summary": report["summary"], "metrics": metrics, "model": report["model"]},
                ensure_ascii=False,
            )
        )
        return 0 if failed == 0 and errored == 0 and failure is None else 1
    finally:
        # Delete only this run's namespace; application observations remain untouched.
        Conversation.objects.filter(session_digest=f"evaluation:{run_token}").delete()
        WeatherData.objects.filter(
            id__in=created_observation_ids, provider=FIXTURE_PROVIDER
        ).delete()
        City.objects.filter(id__in=created_city_ids, name__startswith="ATMOS Eval").delete()


if __name__ == "__main__":
    raise SystemExit(main())
