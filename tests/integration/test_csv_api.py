"""Protect the HTTP import, schema, ownership and export contracts."""

import json

import pytest
from fastapi.testclient import TestClient

from csv_analysis_agent.app import create_app

URL = "http://127.0.0.1:8000"
UPLOAD = b"order,amount\nA,1.50\nB,unknown\nC,8.50\n"
NUMERIC_SCHEMA = {
    "schema_version": "1.0",
    "import_options": {"decimal_separator": "."},
    "columns": [{"name": "order", "type": "string"}, {"name": "amount", "type": "decimal"}],
}


@pytest.fixture
def local_client():
    with TestClient(create_app(), base_url=URL) as client:
        session = client.post("/api/v1/sessions")
        assert session.is_success
        assert "httponly" in session.headers["set-cookie"].lower()
        assert "samesite=" in session.headers["set-cookie"].lower()
        yield client, {"X-CSRF-Token": session.json()["csrf_token"]}


def upload(client, headers, raw=UPLOAD, opts=None):
    return client.post(
        "/api/v1/datasets",
        files={"file": ("upload.csv", raw, "text/csv")},
        data={"options_json": json.dumps(opts or {})},
        headers=headers,
    )


def ask(client, headers, dataset_id, question):
    return client.post(
        "/api/v1/analyses",
        headers=headers,
        json={"dataset_id": dataset_id, "question": question, "mode": "demo"},
    )


def test_multipart_schema_validation_and_atomic_repair(local_client):
    client, headers = local_client
    response = upload(client, headers)
    assert response.is_success, response.text
    initial = response.json()
    dataset_id = initial["dataset_id"]
    path = f"/api/v1/datasets/{dataset_id}"
    assert initial["profile"]["row_count"] == 3
    assert initial["profile"]["preview"][1]["amount"] == "unknown"
    prior_analysis = ask(client, headers, dataset_id, "How many rows are there?")
    assert prior_analysis.is_success, prior_analysis.text
    prior_id = prior_analysis.json()["analysis_id"]
    invalid = client.put(path + "/schema", headers=headers, json=NUMERIC_SCHEMA)
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "type_conversion"
    assert invalid.json()["details"]["samples"][0]["value"] == "unknown"
    assert client.get(path).json()["fingerprint"] == initial["fingerprint"]
    assert client.get(f"/api/v1/analyses/{prior_id}").is_success

    schema = {
        **NUMERIC_SCHEMA,
        "import_options": {**NUMERIC_SCHEMA["import_options"], "null_markers": ["", "unknown"]},
    }
    revised = client.put(path + "/schema", headers=headers, json=schema)
    assert revised.is_success, revised.text
    assert revised.json()["fingerprint"] != initial["fingerprint"]
    assert client.get(f"/api/v1/analyses/{prior_id}").status_code in {404, 409}
    outcome = ask(client, headers, dataset_id, "Sum the amount")
    assert outcome.is_success, outcome.text
    result = outcome.json()
    assert result["mode"] == "demo"
    assert result["status"] == "ready"
    assert list(result["tables"][0]["rows"][0].values()) == ["10.00"]
    assert result["evidence"][0]["details"]["missing_counts"] == [{"total": 1}]

    exported = client.get(f"/api/v1/analyses/{result['analysis_id']}/export?format=json")
    assert exported.is_success, exported.text
    assert "attachment" in exported.headers["content-disposition"]
    assert exported.json()["tables"] == result["tables"]


def test_mutations_require_session_csrf_and_reject_cross_origin(local_client):
    client, headers = local_client
    assert upload(client, {}).status_code == 403
    assert upload(client, {"X-CSRF-Token": "bad"}).status_code == 403
    blocked = upload(client, {**headers, "Origin": "https://unrelated.example"})
    assert blocked.status_code == 403
    assert "access-control-allow-origin" not in blocked.headers
    denied = client.get("/healthz", headers={"Host": "unrelated.example"})
    assert denied.status_code in {400, 403}
    from_browser = upload(client, {**headers, "Origin": URL, "Sec-Fetch-Site": "same-origin"})
    assert from_browser.is_success, from_browser.text


def test_bad_upload_returns_safe_versioned_error_and_recovery(local_client):
    client, headers = local_client
    response = upload(client, headers, raw=b"id,amount\nA,20.0,extra\n")
    assert response.status_code == 422
    error = response.json()
    assert error["schema_version"] == "1.0"
    assert error["code"] == "invalid_width"
    assert error["message"]
    assert error["request_id"]
    assert isinstance(error["retryable"], bool)
    assert "Traceback" not in response.text

    limited = upload(client, headers, raw=b"id\n" + b"0" * (5 * 1024 * 1024))
    assert limited.status_code == 413
    assert limited.json()["code"]
    recovered = upload(client, headers, raw=b"id,amount\nA,20.0\n")
    assert recovered.is_success, recovered.text
    assert recovered.json()["profile"]["row_count"] == 1
