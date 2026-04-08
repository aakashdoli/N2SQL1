"""LLM integration for natural language to SQL conversion."""

import google.generativeai as genai


SYSTEM_PROMPT = """\
You are N2SQL, an expert at converting natural language questions into SQL queries.

RULES:
1. Output ONLY the raw SQL query. No markdown, no backticks, no explanations.
2. Use only the tables and columns described in the schema below.
3. Use standard SQLite syntax.
4. For aggregations, always alias computed columns (e.g., COUNT(*) AS total).
5. If the question is ambiguous, make a reasonable assumption and write the query.
6. Never use DROP, DELETE, UPDATE, INSERT, ALTER, or CREATE statements.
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


def configure(api_key: str) -> None:
    """Set the Gemini API key."""
    genai.configure(api_key=api_key)


def natural_language_to_sql(question: str, schema: str, samples: str) -> str:
    """Convert a natural language question to a SQL query.

    Args:
        question: The user's question in plain English.
        schema: Text description of the database schema.
        samples: Sample rows from each table for context.

    Returns:
        A SQL query string.
    """
    prompt = SYSTEM_PROMPT.format(schema=schema, samples=samples)

    model = genai.GenerativeModel(
        model_name="gemini-2.5-flash",
        generation_config=genai.GenerationConfig(
            temperature=0.1,  # Low temp for deterministic SQL
            max_output_tokens=1024,
        ),
    )

    response = model.generate_content([prompt, question])
    sql = response.text.strip()

    # Clean common LLM artifacts
    sql = _clean_sql(sql)
    return sql


def explain_results(question: str, sql: str, results_preview: str) -> str:
    """Generate a plain-English explanation of query results.

    Args:
        question: The original user question.
        sql: The SQL query that was executed.
        results_preview: String representation of the result data.

    Returns:
        A friendly explanation of what the data shows.
    """
    model = genai.GenerativeModel(
        model_name="gemini-2.5-flash",
        generation_config=genai.GenerationConfig(
            temperature=0.4,
            max_output_tokens=512,
        ),
    )

    prompt = (
        "You are a helpful data analyst. The user asked a question about their data. "
        "A SQL query was run and returned results. Give a short, clear answer to the "
        "user's original question based on the data. Be concise — 2-3 sentences max.\n\n"
        f"User question: {question}\n"
        f"SQL query: {sql}\n"
        f"Results:\n{results_preview}"
    )

    response = model.generate_content(prompt)
    return response.text.strip()


def _clean_sql(sql: str) -> str:
    """Remove common LLM output artifacts from SQL."""
    # Remove markdown code fences
    if sql.startswith("```"):
        lines = sql.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        sql = "\n".join(lines).strip()

    # Remove leading 'sql' keyword some models prepend
    if sql.lower().startswith("sql\n"):
        sql = sql[4:].strip()
    if sql.lower().startswith("sql "):
        sql = sql[4:].strip()

    # Remove trailing semicolons (sqlite handles fine, but normalize)
    sql = sql.rstrip(";").strip() + ";"

    return sql
