"""Tests for the N2SQL FastAPI REST API."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from src.seed_docs import seed_handbook_pdf


@pytest.fixture
def api_client(monkeypatch):
    # Ensure tests stay offline even when a local .env provides API keys
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app = create_app(load_default_db=True, demo_dataset="restaurant")
    return TestClient(app), app.state.service


def test_demo_env_defaults_to_pension_and_supports_restaurant(monkeypatch):
    monkeypatch.setenv("N2SQL_LOAD_DEMO", "true")
    monkeypatch.delenv("N2SQL_DEMO", raising=False)
    monkeypatch.delenv("N2SQL_DB_PATH", raising=False)

    pension_app = create_app()
    pension_health = TestClient(pension_app).get("/health").json()
    assert pension_health["database"] == "pension.db"
    assert set(pension_health["tables"]) == {
        "customers",
        "pension_plans",
        "contributions",
        "insurance_policies",
        "claims",
    }

    monkeypatch.setenv("N2SQL_DEMO", "restaurant")
    rest_app = create_app()
    rest_health = TestClient(rest_app).get("/health").json()
    assert rest_health["database"] == "enterprise.db"
    assert len(rest_health["tables"]) == 10


def test_health_and_schema_endpoints(api_client):
    client, _ = api_client
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert len(body["tables"]) == 10

    schema_res = client.get("/api/schema")
    assert schema_res.status_code == 200
    assert len(schema_res.json()["tables"]) == 10


def test_query_sql_with_mocked_llm(api_client):
    client, service = api_client
    mock_llm = MagicMock()
    mock_llm.models.generate_content.side_effect = [
        SimpleNamespace(text="SELECT COUNT(*) AS total FROM stores;"),
        SimpleNamespace(text="There are 12 stores in the database."),
    ]
    service._override_client = mock_llm

    res = client.post(
        "/api/query",
        json={"question": "How many stores are there?", "mode": "sql"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["route"] == "sql"
    assert data["sql"] == "SELECT COUNT(*) AS total FROM stores;"
    assert data["row_count"] == 1
    assert data["rows"] == [{"total": 12}]
    assert data["token_savings_pct"] > 50.0


def test_upload_pdf_and_query_document(api_client, tmp_path):
    client, service = api_client
    pdf_path = seed_handbook_pdf(tmp_path / "test_policy.pdf")

    with open(pdf_path, "rb") as f:
        up = client.post(
            "/api/documents/upload",
            files={"file": ("test_policy.pdf", f, "application/pdf")},
        )
    assert up.status_code == 200
    assert up.json()["source"] == "test_policy.pdf"
    assert up.json()["chunks_indexed"] >= 8

    # Offline document query without LLM key returns top excerpt + citation
    service._override_client = None
    res = client.post(
        "/api/query",
        json={"question": "What is the refund eligibility window?", "mode": "document"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["route"] == "document"
    assert data["citations"][0]["source"] == "test_policy.pdf"
    assert data["citations"][0]["page"] == 2

    # Uploading a second PDF with default replace=True clears the previous document
    pdf_path2 = seed_handbook_pdf(tmp_path / "new_doc.pdf")
    with open(pdf_path2, "rb") as f:
        up2 = client.post(
            "/api/documents/upload",
            files={"file": ("new_doc.pdf", f, "application/pdf")},
        )
    assert up2.status_code == 200
    assert up2.json()["replaced_previous"] is True
    docs = client.get("/api/documents").json()["documents"]
    assert [d["source"] for d in docs] == ["new_doc.pdf"]

    # Delete document
    rm = client.delete("/api/documents/new_doc.pdf")
    assert rm.status_code == 200
    assert rm.json()["chunks_removed"] >= 8


def test_upload_csv_and_delete_database(api_client):
    client, _ = api_client
    csv_bytes = b"item,price\nBurger,8.5\nFries,3.5\n"
    up = client.post(
        "/api/database/upload",
        files={"file": ("menu.csv", csv_bytes, "text/csv")},
        data={"table_name": "menu"},
    )
    assert up.status_code == 200
    assert up.json()["tables"] == ["menu"]
    assert up.json()["rows_loaded"] == 2

    rm = client.delete("/api/database")
    assert rm.status_code == 200
    assert rm.json()["database"] is None
    assert client.get("/health").json()["database"] is None
