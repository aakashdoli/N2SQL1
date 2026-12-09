"""Tests for the LLM module (pure logic and mocked Google GenAI calls)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.llm import (
    _clean_sql,
    _format_history_context,
    create_client,
    explain_results,
    natural_language_to_sql,
)


class TestCleanSql:
    def test_removes_markdown_fences(self):
        raw = "```sql\nSELECT * FROM users;\n```"
        assert _clean_sql(raw) == "SELECT * FROM users;"

    def test_removes_plain_fences(self):
        raw = "```\nSELECT 1;\n```"
        assert _clean_sql(raw) == "SELECT 1;"

    def test_extracts_fenced_sql_from_surrounding_prose(self):
        raw = "Here is the query you requested:\n```sql\nSELECT COUNT(*) FROM users\n```\nHope this helps!"
        assert _clean_sql(raw) == "SELECT COUNT(*) FROM users;"

    def test_removes_sql_prefix(self):
        raw = "sql\nSELECT * FROM t;"
        assert _clean_sql(raw) == "SELECT * FROM t;"

    def test_removes_sql_prefix_inline(self):
        raw = "sql: SELECT * FROM t"
        assert _clean_sql(raw) == "SELECT * FROM t;"

    def test_normalizes_semicolon(self):
        raw = "SELECT 1"
        assert _clean_sql(raw) == "SELECT 1;"

    def test_no_double_semicolon(self):
        raw = "SELECT 1;;"
        assert _clean_sql(raw) == "SELECT 1;"

    def test_already_clean(self):
        raw = "SELECT name FROM users WHERE age > 20;"
        assert _clean_sql(raw) == raw

    def test_empty_string_returns_empty(self):
        assert _clean_sql("") == ""
        assert _clean_sql("   ") == ""
        assert _clean_sql(";") == ""


class TestHistoryFormatting:
    def test_formats_recent_successful_entries(self):
        history = [
            {"question": "Count all", "sql": "SELECT COUNT(*) FROM t;", "error": None},
            {"question": "Broken", "sql": "SELECT bad", "error": "syntax error"},
            {"question": "Avg age", "sql": "SELECT AVG(age) FROM t;", "error": None},
        ]
        formatted = _format_history_context(history)
        assert "Count all" in formatted
        assert "Avg age" in formatted
        assert "Broken" not in formatted

    def test_empty_history(self):
        assert _format_history_context([]) == ""
        assert _format_history_context(None) == ""


class TestGenAIIntegration:
    def _make_mock_client(self, text: str | None):
        client = MagicMock()
        client.models.generate_content.return_value = SimpleNamespace(text=text)
        return client

    def test_create_client_rejects_empty_key(self):
        with pytest.raises(ValueError):
            create_client("   ")

    def test_natural_language_to_sql_uses_client_and_cleans(self):
        client = self._make_mock_client("```sql\nSELECT COUNT(*) AS total FROM users\n```")
        sql = natural_language_to_sql(
            "How many users?",
            schema="Table 'users' (3 rows): id (INTEGER), name (TEXT)",
            samples="Table 'users':\nid name\n1 Alice",
            client=client,
            model="gemini-2.5-flash",
        )
        assert sql == "SELECT COUNT(*) AS total FROM users;"
        client.models.generate_content.assert_called_once()
        kwargs = client.models.generate_content.call_args.kwargs
        assert kwargs["model"] == "gemini-2.5-flash"
        assert "How many users?" in kwargs["contents"]

    def test_natural_language_to_sql_raises_on_empty_response(self):
        client = self._make_mock_client("")
        with pytest.raises(RuntimeError, match="empty response"):
            natural_language_to_sql("Count users", "schema", "samples", client=client)

    def test_explain_results_includes_total_rows(self):
        client = self._make_mock_client("There are 3 users in total.")
        summary = explain_results(
            "How many users?",
            "SELECT COUNT(*) AS total FROM users;",
            "total\n3",
            total_rows=1,
            client=client,
        )
        assert summary == "There are 3 users in total."
        kwargs = client.models.generate_content.call_args.kwargs
        assert "Total rows returned: 1" in kwargs["contents"]

    def test_explain_results_with_doc_context_hybrid(self):
        client = self._make_mock_client(
            "Two suppliers fall below the 4.2 threshold [company_handbook.pdf, p. 6]."
        )
        summary = explain_results(
            "Which suppliers fall below the handbook minimum?",
            "SELECT supplier_name FROM suppliers WHERE reliability_score < 4.2;",
            "supplier_name\nPacific Spice & Sauce\nMetro Paper & Cups",
            total_rows=2,
            doc_context="[Source: company_handbook.pdf, Page 6]\nMinimum reliability score of 4.2.",
            client=client,
        )
        assert "company_handbook.pdf, p. 6" in summary
        kwargs = client.models.generate_content.call_args.kwargs
        assert "Relevant PDF Document Excerpts:" in kwargs["contents"]
