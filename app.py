import os
import tempfile
from pathlib import Path

import streamlit as st
import pandas as pd
from dotenv import load_dotenv

from src.database import (
    build_schema_summary,
    get_sample_rows,
    get_table_names,
    get_table_schema,
    get_row_count,
    load_csv_to_db,
    run_query,
    DB_DIR,
)
from src.llm import configure, natural_language_to_sql, explain_results


load_dotenv()

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="N2SQL — Chat with your Database",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Custom CSS
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    /* Hide default Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}

    /* Query result table */
    .stDataFrame {border-radius: 8px; overflow: hidden;}

    /* SQL code block styling */
    .sql-block {
        background: #1e1e2e;
        color: #cdd6f4;
        padding: 1rem;
        border-radius: 8px;
        font-family: 'JetBrains Mono', 'Fira Code', monospace;
        font-size: 0.85rem;
        overflow-x: auto;
        margin: 0.5rem 0;
    }

    /* Chat message styling */
    .chat-question {
        background: #f0f2f6;
        padding: 0.75rem 1rem;
        border-radius: 12px;
        margin-bottom: 0.5rem;
        border-left: 4px solid #4A90D9;
    }

    .chat-answer {
        background: #e8f4e8;
        padding: 0.75rem 1rem;
        border-radius: 12px;
        margin-bottom: 1rem;
        border-left: 4px solid #4CAF50;
    }

    /* Metric cards */
    div[data-testid="stMetric"] {
        background: #f8f9fa;
        padding: 0.75rem;
        border-radius: 8px;
        border: 1px solid #e9ecef;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Session state defaults
# ---------------------------------------------------------------------------
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

if "db_path" not in st.session_state:
    st.session_state.db_path = None


# ---------------------------------------------------------------------------
# Sidebar — API key + database setup
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## ⚙️ Configuration")

    # API key
    api_key = st.text_input(
        "Google Gemini API Key",
        type="password",
        value=os.getenv("GOOGLE_API_KEY", ""),
        help="Get a free key at https://aistudio.google.com/apikey",
    )

    st.divider()
    st.markdown("## 📁 Database")

    # Database source selector
    db_source = st.radio(
        "Choose data source",
        ["Upload CSV", "Use demo dataset", "Upload SQLite DB"],
        index=1,
    )

    if db_source == "Upload CSV":
        uploaded = st.file_uploader("Upload a CSV file", type=["csv"])
        table_name = st.text_input("Table name", value="data", help="Name for the SQL table")

        if uploaded and table_name:
            # Save uploaded CSV to temp file, then load into SQLite
            with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
                tmp.write(uploaded.getvalue())
                tmp_path = tmp.name

            db_path = str(DB_DIR / f"{table_name}.db")
            try:
                rows = load_csv_to_db(tmp_path, db_path, table_name)
                st.session_state.db_path = db_path
                st.success(f"Loaded {rows} rows into table '{table_name}'")
            except Exception as e:
                st.error(f"Failed to load CSV: {e}")
            finally:
                os.unlink(tmp_path)

    elif db_source == "Use demo dataset":
        demo_db = DB_DIR / "demo.db"
        if demo_db.exists():
            st.session_state.db_path = str(demo_db)
            st.info("Using McDonald's survey demo dataset")
        else:
            st.warning("Demo DB not found. Run `python -m src.seed_db` first.")
            # Auto-seed if CSV is available
            csv_path = Path(__file__).parent / "data" / "mcdonalds.csv"
            if csv_path.exists():
                from src.seed_db import seed
                seed()
                st.session_state.db_path = str(demo_db)
                st.rerun()

    elif db_source == "Upload SQLite DB":
        uploaded_db = st.file_uploader("Upload a .db file", type=["db", "sqlite", "sqlite3"])
        if uploaded_db:
            db_path = str(DB_DIR / uploaded_db.name)
            with open(db_path, "wb") as f:
                f.write(uploaded_db.getvalue())
            st.session_state.db_path = db_path
            st.success(f"Loaded database: {uploaded_db.name}")

    # Show schema info if DB is loaded
    if st.session_state.db_path:
        st.divider()
        st.markdown("### 📊 Schema")
        tables = get_table_names(st.session_state.db_path)
        for table in tables:
            cols = get_table_schema(st.session_state.db_path, table)
            count = get_row_count(st.session_state.db_path, table)
            with st.expander(f"**{table}** ({count} rows)"):
                for col in cols:
                    st.markdown(f"- `{col['name']}` *{col['type']}*")

    # Clear chat
    st.divider()
    if st.button("🗑️ Clear chat history", use_container_width=True):
        st.session_state.chat_history = []
        st.rerun()


# ---------------------------------------------------------------------------
# Main area
# ---------------------------------------------------------------------------
st.markdown("# 💬 N2SQL")
st.markdown("Ask questions about your data in plain English. I'll write the SQL and fetch the answer.")

# Validation
if not api_key:
    st.warning("Enter your Google Gemini API key in the sidebar to get started.")
    st.stop()

if not st.session_state.db_path:
    st.warning("Load a database or CSV from the sidebar to get started.")
    st.stop()

# Configure Gemini
configure(api_key)

db_path = st.session_state.db_path
schema = build_schema_summary(db_path)

# Build sample data context
tables = get_table_names(db_path)
samples_parts = []
for t in tables:
    sample = get_sample_rows(db_path, t, n=3)
    samples_parts.append(f"Table '{t}':\n{sample.to_string(index=False)}")
samples_text = "\n\n".join(samples_parts)


# ---------------------------------------------------------------------------
# Display chat history
# ---------------------------------------------------------------------------
for entry in st.session_state.chat_history:
    with st.chat_message("user"):
        st.markdown(entry["question"])
    with st.chat_message("assistant"):
        st.markdown(f"**SQL Query:**")
        st.code(entry["sql"], language="sql")
        if entry.get("error"):
            st.error(entry["error"])
        else:
            st.dataframe(entry["data"], use_container_width=True)
            if entry.get("explanation"):
                st.markdown(f"**💡 {entry['explanation']}**")


# ---------------------------------------------------------------------------
# Chat input
# ---------------------------------------------------------------------------
question = st.chat_input("Ask a question about your data...")

if question:
    # Show user message immediately
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        entry = {"question": question, "sql": "", "data": None, "error": None, "explanation": None}

        # Step 1: Generate SQL
        with st.spinner("Generating SQL query..."):
            try:
                sql = natural_language_to_sql(question, schema, samples_text)
                entry["sql"] = sql
                st.markdown("**SQL Query:**")
                st.code(sql, language="sql")
            except Exception as e:
                entry["error"] = f"Failed to generate SQL: {e}"
                st.error(entry["error"])
                st.session_state.chat_history.append(entry)
                st.stop()

        # Step 2: Execute query
        with st.spinner("Running query..."):
            try:
                df = run_query(sql, db_path)
                entry["data"] = df
                st.dataframe(df, use_container_width=True)

                # Show row count
                st.caption(f"Returned {len(df)} row{'s' if len(df) != 1 else ''}")
            except Exception as e:
                entry["error"] = f"Query execution failed: {e}"
                st.error(entry["error"])
                st.session_state.chat_history.append(entry)
                st.stop()

        # Step 3: Explain results
        with st.spinner("Analyzing results..."):
            try:
                preview = df.head(20).to_string(index=False)
                explanation = explain_results(question, sql, preview)
                entry["explanation"] = explanation
                st.markdown(f"**💡 {explanation}**")
            except Exception:
                pass  # Explanation is optional; don't block on failure

        st.session_state.chat_history.append(entry)
