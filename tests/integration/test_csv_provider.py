"""Exercise real provider request construction with deterministic HTTP fixtures."""

import json

import httpx
import pytest

from csv_analysis_agent.agent import analyze
from csv_analysis_agent.errors import AppError
from csv_analysis_agent.evaluation import _aggregate, _metric, _mock_provider, _plan, _sample


def _completion(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(content)}}]})


def test_provider_schema_repair_and_grounded_interpretation():
    view = _sample()
    question = "How many rows are there?"
    plan = _plan(view, _aggregate(_metric("count_rows")), question=question).model_dump(
        mode="json", exclude_unset=True
    )
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.path == "/v1/chat/completions"
        assert body["model"] == "fixture-only"
        assert body["stream"] is False
        if len(requests) == 1:
            return _completion({**plan, "unexpected": True})
        if len(requests) == 2:
            assert "INVALID_PROVIDER_OUTPUT" in body["messages"][-1]["content"]
            return _completion(plan)
        verification = json.loads(body["messages"][-1]["content"])
        evidence_id = verification["evidence"][0]["id"]
        return _completion(
            {"text": "The table reports the record count.", "evidence_ids": [evidence_id]}
        )

    provider = _mock_provider(respond)
    result = analyze(view, question, mode="openai_compatible", provider=provider)
    assert result.status == "ready"
    assert result.mode == "openai_compatible"
    assert result.execution.tool_calls == 1
    assert result.execution.model_calls == 3
    assert result.tables[0].rows == [{"value": 8}]
    assert result.explanation == "The table reports the record count."


@pytest.mark.parametrize(
    "narration",
    ["The total is twenty dollars.", "The total is Ⅳ dollars.", "The total is einundzwanzig."],
)
def test_provider_explanation_rejects_spelled_and_unicode_quantities(narration):
    fixture = _sample()
    question = "What is the total amount?"
    plan = _plan(fixture, _aggregate(_metric("sum", "amount")), question=question).model_dump(
        mode="json", exclude_unset=True
    )

    def respond(request):
        data = json.loads(json.loads(request.content)["messages"][-1]["content"])
        if "evidence" not in data:
            return _completion(plan)
        return _completion({"text": narration, "evidence_ids": [data["evidence"][0]["id"]]})

    result = analyze(fixture, question, mode="openai_compatible", provider=_mock_provider(respond))
    assert result.mode == "openai_compatible"
    assert result.execution.model_calls == 2
    assert result.tables[0].rows == [{"value": "170.00"}]
    assert narration not in result.explanation
    assert any("grounding checks" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    ("status", "code", "attempts"),
    [(401, "PROVIDER_AUTH", 1), (429, "PROVIDER_RATE_LIMIT", 2)],
)
def test_http_provider_failures_do_not_return_a_demo_result(status, code, attempts):
    provider = _mock_provider(
        lambda request: httpx.Response(status, text="Synthetic raw provider detail")
    )
    with pytest.raises(AppError) as failure:
        analyze(_sample(), "How many rows are there?", mode="openai_compatible", provider=provider)
    assert failure.value.code == code
    assert provider.calls == attempts
    assert failure.value.details["execution"]["tool_calls"] == 0
    assert "Synthetic raw" not in str(failure.value)
