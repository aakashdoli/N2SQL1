"""Tests for the LLM module — only tests pure functions (no API calls)."""

from src.llm import _clean_sql


class TestCleanSql:
    def test_removes_markdown_fences(self):
        raw = "```sql\nSELECT * FROM users;\n```"
        assert _clean_sql(raw) == "SELECT * FROM users;"

    def test_removes_plain_fences(self):
        raw = "```\nSELECT 1;\n```"
        assert _clean_sql(raw) == "SELECT 1;"

    def test_removes_sql_prefix(self):
        raw = "sql\nSELECT * FROM t;"
        assert _clean_sql(raw) == "SELECT * FROM t;"

    def test_removes_sql_prefix_inline(self):
        raw = "sql SELECT * FROM t"
        assert _clean_sql(raw) == "SELECT * FROM t;"

    def test_normalizes_semicolon(self):
        raw = "SELECT 1"
        assert _clean_sql(raw) == "SELECT 1;"

    def test_no_double_semicolon(self):
        raw = "SELECT 1;"
        assert _clean_sql(raw) == "SELECT 1;"

    def test_already_clean(self):
        raw = "SELECT name FROM users WHERE age > 20;"
        assert _clean_sql(raw) == raw
