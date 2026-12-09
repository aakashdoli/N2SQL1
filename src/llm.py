"""LLM integration for natural language to SQL conversion using Google GenAI."""

from __future__ import annotations

import re
from typing import Any

from google import genai
from google.genai import types

from src.bedrock import (
    BEDROCK_CLAUDE_MODELS,
    DEFAULT_BEDROCK_MODEL,
    BedrockClient,
    create_bedrock_client,
)

DEFAULT_MODEL = "gemini-2.5-flash"
AVAILABLE_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
)

PROVIDERS = ("gemini", "bedrock")

_CODE_FENCE_RE = re.compile(r"```(?:sql)?\s*\n?(.*?)```", re.IGNORECASE | re.DOTALL)

SYSTEM_PROMPT = """\
You are N2SQL, an expert at converting natural language questions into SQLite queries.

RULES:
1. Output ONLY the raw SQL query. No markdown, no backticks, no explanations.
2. Use only the tables and columns described in the schema below.
3. Use standard SQLite syntax.
4. For aggregations, always alias computed columns (e.g., COUNT(*) AS total).
5. If the question is ambiguous, make a reasonable assumption and write the query.
6. Write ONLY read-only SELECT or WITH queries. Never use DROP, DELETE, UPDATE,
   INSERT, ALTER, CREATE, PRAGMA, or ATTACH statements.
7. Keep queries efficient — avoid SELECT * when specific columns are requested.
8. When the user asks about "top N", "first N", or "from row X to Y", use a subquery
   to limit rows BEFORE aggregating. NEVER put LIMIT on an aggregate directly.

EXAMPLES OF CORRECT "TOP N" QUERIES:
- "How many of the first 10 people find it yummy?"
  SELECT COUNT(*) AS total FROM (SELECT * FROM survey LIMIT 10) WHERE yummy = 'Yes'
- "What is the average age of the top 20 rows?"
  SELECT AVG(Age) AS avg_age FROM (SELECT * FROM survey LIMIT 20)
- "From rows 5 to 15, how many are female?"
  SELECT COUNT(*) AS total FROM (SELECT * FROM survey LIMIT 11 OFFSET 4) WHERE Gender = 'Female'

EXAMPLES OF WRONG QUERIES (never do this):
- SELECT COUNT(*) FROM survey WHERE yummy = 'Yes' LIMIT 10  -- WRONG: LIMIT on COUNT returns same result

DATABASE SCHEMA:
{schema}

SAMPLE DATA (first 3 rows of each table):
{samples}
"""


def create_client(api_key: str) -> genai.Client:
    """Create a Google GenAI client for the provided API key."""
    key = api_key.strip()
    if not key:
        raise ValueError("A non-empty Google Gemini API key is required.")
    return genai.Client(api_key=key)


def _extract_response_text(response) -> str:
    """Safely extract non-empty text from a GenAI response."""
    text = getattr(response, "text", None)
    if not text or not text.strip():
        raise RuntimeError(
            "Gemini returned an empty response. Try rephrasing your question."
        )
    return text.strip()


def _format_history_context(history: list[dict] | None, max_turns: int = 3) -> str:
    """Format recent chat history turns so the LLM can answer follow-up questions."""
    if not history:
        return ""

    recent = [
        entry
        for entry in history[-max_turns:]
        if entry.get("question") and entry.get("sql") and not entry.get("error")
    ]
    if not recent:
        return ""

    lines = ["PREVIOUS CONVERSATION (for follow-up context):"]
    for entry in recent:
        lines.append(f"- Question: {entry['question']}")
        lines.append(f"  SQL: {entry['sql']}")
    return "\n".join(lines) + "\n\n"


def generate_text(
    client: Any,
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    system_instruction: str | None = None,
    temperature: float = 0.1,
    max_output_tokens: int = 1024,
    json_mode: bool = False,
) -> str:
    """Unified text generation supporting both Google Gemini and AWS Bedrock (Claude)."""
    if isinstance(client, BedrockClient):
        return client.generate(
            prompt,
            model=model,
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            json_mode=json_mode,
        )

    config_kwargs: dict[str, Any] = {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
    }
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if json_mode:
        config_kwargs["response_mime_type"] = "application/json"

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(**config_kwargs),
    )
    return _extract_response_text(response)


def natural_language_to_sql(
    question: str,
    schema: str,
    samples: str,
    *,
    api_key: str | None = None,
    client: genai.Client | BedrockClient | None = None,
    model: str = DEFAULT_MODEL,
    history: list[dict] | None = None,
) -> str:
    """Convert a natural language question to a SQL query.

    Args:
        question: The user's question in plain English.
        schema: Text description of the database schema.
        samples: Sample rows from each table for context.
        api_key: Google Gemini API key (used if `client` is not provided).
        client: Pre-configured Gemini `genai.Client` or AWS `BedrockClient`.
        model: Model name / Bedrock model ID to use.
        history: Optional recent chat history for follow-up questions.

    Returns:
        A cleaned SQL query string.
    """
    llm_client = client or create_client(api_key or "")
    system_instruction = SYSTEM_PROMPT.format(schema=schema, samples=samples)
    history_prefix = _format_history_context(history)
    user_prompt = f"{history_prefix}Current question: {question}" if history_prefix else question

    raw_sql = generate_text(
        llm_client,
        user_prompt,
        model=model,
        system_instruction=system_instruction,
        temperature=0.1,
        max_output_tokens=1024,
    )
    cleaned = _clean_sql(raw_sql)
    if not cleaned:
        raise RuntimeError("Model did not produce a valid SQL query.")
    return cleaned


def explain_results(
    question: str,
    sql: str,
    results_preview: str,
    *,
    total_rows: int | None = None,
    doc_context: str | None = None,
    api_key: str | None = None,
    client: genai.Client | BedrockClient | None = None,
    model: str = DEFAULT_MODEL,
) -> str:
    """Generate a plain-English explanation of query results (optionally with PDF context)."""
    llm_client = client or create_client(api_key or "")
    row_note = f"Total rows returned: {total_rows}\n" if total_rows is not None else ""
    doc_section = f"\nRelevant PDF Document Excerpts:\n{doc_context}\n" if doc_context else ""

    prompt = (
        f"User question: {question}\n"
        f"SQL query: {sql}\n"
        f"{row_note}"
        f"Results preview:\n{results_preview}"
        f"{doc_section}"
    )

    system_msg = (
        "You are a helpful data analyst. Give a short, accurate answer to "
        "the user's original question based strictly on the SQL results provided. "
        "Be concise — 2 to 3 sentences max."
    )
    if doc_context:
        system_msg += (
            " Combine the SQL results with the relevant policy rules or thresholds from "
            "the PDF excerpts directly, without adding inline filename/page brackets."
        )

    return generate_text(
        llm_client,
        prompt,
        model=model,
        system_instruction=system_msg,
        temperature=0.3,
        max_output_tokens=512,
    )


def _clean_sql(sql: str) -> str:
    """Remove common LLM output artifacts from generated SQL."""
    text = sql.strip()
    if not text:
        return ""

    # Extract SQL from markdown code fences even if surrounded by prose
    fence_match = _CODE_FENCE_RE.search(text)
    if fence_match:
        text = fence_match.group(1).strip()
    elif text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()

    # Remove leading 'sql' keyword some models prepend
    if re.match(r"^sql[\s:]+", text, re.IGNORECASE):
        text = re.sub(r"^sql[\s:]+", "", text, count=1, flags=re.IGNORECASE).strip()

    if not text:
        return ""

    # Normalize trailing semicolon
    text = text.rstrip(";").strip()
    if not text:
        return ""
    return f"{text};"
