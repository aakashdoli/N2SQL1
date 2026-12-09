"""N2SQL — Agentic SQL + PDF Document RAG Workspace with 30-Question Benchmark."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.database import (
    DB_DIR,
    ReadOnlyQueryError,
    build_schema_summary,
    get_row_count,
    get_sample_rows,
    get_table_names,
    get_table_schema,
    load_csv_to_db,
    run_query,
    sanitize_db_filename,
    validate_sqlite_db,
    validate_table_name,
)
from src.evaluation import load_latest_results, run_evaluation
from src.llm import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    create_client,
    explain_results,
    natural_language_to_sql,
)
from src.rag.doc_rag import DocumentRAG
from src.rag.embeddings import get_embedding_function
from src.rag.schema_rag import CHROMA_DIR, SchemaRAG, estimate_tokens
from src.router import RouteDecision, route_question
from src.seed_docs import HANDBOOK_PDF_FILE, seed_handbook_pdf
from src.seed_enterprise import ENTERPRISE_DB_FILE, TABLE_DESCRIPTIONS, seed_enterprise

load_dotenv()

ENTERPRISE_EXAMPLES = [
    ("🗄️ SQL", "What is the total revenue from completed orders by store region?"),
    ("📄 PDF", "What is the refund eligibility window and manager approval threshold?"),
    ("📄 PDF", "What are the point thresholds and perks for the Platinum loyalty tier?"),
    ("🔀 Hybrid", "Which suppliers fall below the minimum reliability score in the handbook?"),
]

PDF_ONLY_EXAMPLES = [
    ("📄 PDF", "What is the refund eligibility window and manager approval threshold?"),
    ("📄 PDF", "What are the point thresholds and perks for the Platinum loyalty tier?"),
    ("📄 PDF", "What is the drive-thru speed SLA and weekday lunch peak staffing minimum?"),
    ("📄 PDF", "What are the support ticket SLA targets and data breach notification window?"),
]

SURVEY_EXAMPLES = [
    ("🗄️ SQL", "How many people find the food both tasty and healthy?"),
    ("🗄️ SQL", "What is the average age and Like score by visit frequency?"),
    ("📄 PDF", "What is the refund eligibility window and manager approval threshold?"),
    ("📄 PDF", "What are the employee meal discounts and PTO accrual rules?"),
]

# ---------------------------------------------------------------------------
# Page config & minimal CSS
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="N2SQL — SQL + PDF Document RAG",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    .stDataFrame {border-radius: 8px; overflow: hidden;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Helpers & cached loaders
# ---------------------------------------------------------------------------
def _bytes_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


@st.cache_data(show_spinner=False)
def load_full_db_context(db_path: str, mtime: float) -> tuple[str, str, list[dict]]:
    """Build cached full schema summary, sample rows text, and sidebar metadata."""
    del mtime
    schema = build_schema_summary(db_path)
    tables = get_table_names(db_path)

    samples_parts: list[str] = []
    table_meta: list[dict] = []
    for table in tables:
        cols = get_table_schema(db_path, table)
        count = get_row_count(db_path, table)
        sample = get_sample_rows(db_path, table, n=3)
        samples_parts.append(f"Table '{table}':\n{sample.to_string(index=False)}")
        table_meta.append({"name": table, "count": count, "columns": cols})

    return schema, "\n\n".join(samples_parts), table_meta


@st.cache_resource(show_spinner=False)
def get_schema_rag(
    db_path: str,
    mtime: float,
    embedding_mode: str,
    api_key_hash: str,
    api_key: str,
) -> SchemaRAG:
    """Create and cache a ChromaDB SchemaRAG index for the active database."""
    del mtime, api_key_hash
    ef = get_embedding_function(embedding_mode, api_key=api_key or None)
    rag = SchemaRAG(persist_dir=CHROMA_DIR / "schema", embedding_function=ef)
    desc_map = (
        TABLE_DESCRIPTIONS
        if Path(db_path).resolve() == ENTERPRISE_DB_FILE.resolve()
        else None
    )
    rag.index_database(db_path, table_descriptions=desc_map)
    return rag


@st.cache_resource(show_spinner=False)
def get_doc_rag(embedding_mode: str, api_key_hash: str, api_key: str) -> DocumentRAG:
    """Create and cache the ChromaDB DocumentRAG store."""
    del api_key_hash
    ef = get_embedding_function(embedding_mode, api_key=api_key or None)
    return DocumentRAG(persist_dir=CHROMA_DIR / "docs", embedding_function=ef)


def _index_uploaded_pdfs(
    uploaded_pdfs: list,
    doc_rag: DocumentRAG,
    embedding_mode: str,
) -> list[str]:
    """Index uploaded Streamlit PDF files into ChromaDB, skipping duplicates."""
    messages: list[str] = []
    for pdf_file in uploaded_pdfs:
        payload = pdf_file.getvalue()
        pdf_sig = f"{embedding_mode}:{pdf_file.name}:{_bytes_digest(payload)}"
        if pdf_sig not in st.session_state.indexed_pdf_sigs:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(payload)
                tmp_path = tmp.name
            try:
                chunks_added = doc_rag.index_pdf(tmp_path, source_name=pdf_file.name)
                st.session_state.indexed_pdf_sigs.add(pdf_sig)
                messages.append(f"Indexed `{pdf_file.name}` ({chunks_added} chunks)")
            except Exception as err:
                st.error(f"Failed to index `{pdf_file.name}`: {err}")
            finally:
                Path(tmp_path).unlink(missing_ok=True)
    return messages


def _render_citations(citations: list[dict], *, expanded: bool = True) -> None:
    """Render PDF source citations with filename, page number, score, and snippet."""
    if not citations:
        return
    with st.expander(f"📚 PDF Sources ({len(citations)} retrieved excerpts)", expanded=expanded):
        for c in citations:
            st.markdown(
                f"**📄 {c['source']} — Page {c['page']}** "
                f"*(relevance: {c['score']:.2f})*"
            )
            st.caption(c["text"])
            st.divider()


def _render_result_block(entry: dict, idx: int) -> None:
    """Render an assistant turn for SQL, Document RAG, or Hybrid mode."""
    route = entry.get("route", "sql")
    route_reason = entry.get("route_reason", "")
    route_conf = entry.get("route_confidence")

    route_labels = {
        "sql": "🗄️ Routed to **SQL Database**",
        "document": "📄 Routed to **PDF Document RAG**",
        "hybrid": "🔀 Routed to **Hybrid (SQL + PDF RAG)**",
    }
    badge = route_labels.get(route, f"Routed to **{route}**")
    if route_conf is not None:
        badge += f" ({int(route_conf * 100)}% confidence)"
    if route_reason:
        badge += f" — *{route_reason}*"
    st.caption(badge)

    if entry.get("error"):
        if entry.get("sql"):
            st.code(entry["sql"], language="sql")
        st.error(entry["error"])
        if entry.get("citations"):
            _render_citations(entry["citations"], expanded=False)
        return

    if route in ("sql", "hybrid"):
        rag_tables = entry.get("rag_tables")
        if rag_tables:
            saved = entry.get("token_savings_pct")
            table_badges = ", ".join(
                f"`{t['table_name']}` ({t['score']:.2f})" for t in rag_tables
            )
            savings_note = f" · **{saved:.0f}% fewer schema tokens**" if saved is not None else ""
            st.caption(f"🔎 Schema RAG selected: {table_badges}{savings_note}")

        if entry.get("sql"):
            st.markdown("**SQL Query:**")
            st.code(entry["sql"], language="sql")

        df: pd.DataFrame | None = entry.get("data")
        if df is not None:
            st.dataframe(df, width="stretch")
            row_count = len(df)
            col_cap, col_dl = st.columns([3, 1])
            with col_cap:
                st.caption(f"Returned {row_count} row{'s' if row_count != 1 else ''}")
            with col_dl:
                if row_count > 0:
                    st.download_button(
                        label="⬇️ Download CSV",
                        data=df.to_csv(index=False).encode("utf-8"),
                        file_name=f"n2sql_result_{idx + 1}.csv",
                        mime="text/csv",
                        key=f"download_{idx}",
                    )

        if entry.get("explanation"):
            st.markdown(f"**💡 {entry['explanation']}**")
        elif entry.get("explanation_warning"):
            st.caption(f"⚠️ {entry['explanation_warning']}")

        if entry.get("citations"):
            _render_citations(entry["citations"], expanded=True)
    else:
        if entry.get("answer"):
            st.markdown(entry["answer"])
        if entry.get("citations"):
            _render_citations(entry["citations"], expanded=True)


# ---------------------------------------------------------------------------
# Session state defaults
# ---------------------------------------------------------------------------
st.session_state.setdefault("chat_history", [])
st.session_state.setdefault("db_path", None)
st.session_state.setdefault("uploaded_csv_sig", None)
st.session_state.setdefault("uploaded_db_sig", None)
st.session_state.setdefault("indexed_pdf_sigs", set())
st.session_state.setdefault("pending_question", None)
st.session_state.setdefault("eval_report", None)
st.session_state.setdefault("include_demo_pdf", True)

if st.session_state.eval_report is None:
    st.session_state.eval_report = load_latest_results()


# ---------------------------------------------------------------------------
# Sidebar — Configuration, SQL Database, PDF RAG, Routing
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## ⚙️ Configuration")

    api_key = st.text_input(
        "Google Gemini API Key",
        type="password",
        value=os.getenv("GOOGLE_API_KEY", ""),
        help="Get a free key at https://aistudio.google.com/apikey",
    )

    selected_model = st.selectbox(
        "Gemini Model",
        options=list(AVAILABLE_MODELS),
        index=AVAILABLE_MODELS.index(DEFAULT_MODEL),
    )

    embed_choice = st.selectbox(
        "Vector Embeddings (ChromaDB)",
        options=["Local (Fast & Offline)", "Gemini Embeddings (API)"],
        index=0,
        help="Local embeddings work offline with zero cost; Gemini uses gemini-embedding-001.",
    )
    embedding_mode = "gemini" if (embed_choice.startswith("Gemini") and api_key) else "local"
    if embed_choice.startswith("Gemini") and not api_key:
        st.caption("ℹ️ Enter an API key to use Gemini embeddings (using local for now).")

    api_key_hash = _bytes_digest(api_key.encode("utf-8")) if api_key else "none"

    st.divider()
    st.markdown("## 🗄️ SQL Database & Schema RAG")

    db_source = st.radio(
        "Choose SQL data source",
        [
            "Enterprise Demo (10 tables)",
            "McDonald's Survey Demo (1 table)",
            "Upload CSV",
            "Upload SQLite DB",
            "None (PDFs only)",
        ],
        index=0,
    )

    active_db_path: str | None = None

    if db_source == "Enterprise Demo (10 tables)":
        if not ENTERPRISE_DB_FILE.exists():
            with st.spinner("Creating 10-table enterprise demo database..."):
                seed_enterprise(ENTERPRISE_DB_FILE)
        active_db_path = str(ENTERPRISE_DB_FILE)
        st.info("QuickBite Restaurant Group — 10 tables")

    elif db_source == "McDonald's Survey Demo (1 table)":
        demo_db = DB_DIR / "demo.db"
        if not demo_db.exists():
            csv_path = Path(__file__).parent / "data" / "mcdonalds.csv"
            if csv_path.exists():
                from src.seed_db import seed

                with st.spinner("Creating McDonald's demo database..."):
                    seed()
        if demo_db.exists():
            active_db_path = str(demo_db)
            st.info("McDonald's survey dataset (1,453 rows)")

    elif db_source == "Upload CSV":
        uploaded_csv = st.file_uploader("Upload a CSV file", type=["csv"])
        raw_table_name = st.text_input(
            "Table name",
            value="data",
            help="Letters, numbers, and underscores only.",
        )
        if uploaded_csv and raw_table_name:
            try:
                safe_table = validate_table_name(raw_table_name)
            except ValueError as err:
                st.error(str(err))
            else:
                payload = uploaded_csv.getvalue()
                sig = f"{_bytes_digest(payload)}:{safe_table}"
                target_db = DB_DIR / f"csv_{safe_table}_{_bytes_digest(payload)[:8]}.db"

                if st.session_state.uploaded_csv_sig != sig or not target_db.exists():
                    with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
                        tmp.write(payload)
                        tmp_path = tmp.name
                    try:
                        rows = load_csv_to_db(tmp_path, str(target_db), safe_table)
                        st.session_state.uploaded_csv_sig = sig
                        st.session_state.uploaded_csv_rows = rows
                    except Exception as err:
                        st.error(f"Failed to load CSV: {err}")
                        target_db.unlink(missing_ok=True)
                    finally:
                        Path(tmp_path).unlink(missing_ok=True)

                if target_db.exists():
                    active_db_path = str(target_db)
                    cnt = st.session_state.get("uploaded_csv_rows")
                    if cnt is not None:
                        st.success(f"Loaded {cnt:,} rows into `{safe_table}`")

    elif db_source == "Upload SQLite DB":
        uploaded_db = st.file_uploader("Upload a SQLite file", type=["db", "sqlite", "sqlite3"])
        if uploaded_db:
            try:
                safe_name = sanitize_db_filename(uploaded_db.name)
            except ValueError as err:
                st.error(str(err))
            else:
                payload = uploaded_db.getvalue()
                sig = f"{_bytes_digest(payload)}:{safe_name}"
                target_db = DB_DIR / f"upload_{_bytes_digest(payload)[:8]}_{safe_name}"

                if st.session_state.uploaded_db_sig != sig or not target_db.exists():
                    target_db.write_bytes(payload)
                    if not validate_sqlite_db(str(target_db)):
                        target_db.unlink(missing_ok=True)
                        st.error("Uploaded file is not a valid SQLite database.")
                    else:
                        st.session_state.uploaded_db_sig = sig

                if target_db.exists():
                    active_db_path = str(target_db)
                    st.success(f"Loaded database: `{safe_name}`")

    elif db_source == "None (PDFs only)":
        active_db_path = None
        st.info("SQL disabled — answering strictly from PDF documents.")

    if active_db_path != st.session_state.db_path:
        st.session_state.db_path = active_db_path
        st.session_state.chat_history = []

    use_schema_rag = st.toggle(
        "Enable Schema RAG (ChromaDB)",
        value=True,
        disabled=active_db_path is None,
        help="Retrieve only the most relevant tables per question instead of sending the full schema.",
    )
    schema_top_k = st.slider(
        "Schema RAG Top-K tables",
        min_value=1,
        max_value=10,
        value=3,
        disabled=(not use_schema_rag or active_db_path is None),
    )

    full_schema = ""
    full_samples = ""
    table_meta: list[dict] = []
    schema_rag: SchemaRAG | None = None

    if st.session_state.db_path and Path(st.session_state.db_path).exists():
        mtime = Path(st.session_state.db_path).stat().st_mtime
        full_schema, full_samples, table_meta = load_full_db_context(
            st.session_state.db_path, mtime
        )
        if use_schema_rag and table_meta:
            schema_rag = get_schema_rag(
                st.session_state.db_path, mtime, embedding_mode, api_key_hash, api_key
            )

        with st.expander(f"📊 Database Schema ({len(table_meta)} tables)", expanded=False):
            for tbl in table_meta:
                st.markdown(f"**{tbl['name']}** ({tbl['count']:,} rows)")
                col_names = ", ".join(f"`{c['name']}`" for c in tbl["columns"])
                st.caption(col_names)
        st.caption("🔒 Read-only SQLite mode enforced")

    # -----------------------------------------------------------------------
    # Quick PDF controls in sidebar (also available full-width in Documents tab)
    # -----------------------------------------------------------------------
    st.divider()
    st.markdown("## 📄 PDF Documents")

    doc_rag = get_doc_rag(embedding_mode, api_key_hash, api_key)

    include_demo_pdf = st.toggle(
        "Include Demo Handbook PDF (8 pages)",
        key="include_demo_pdf",
        help="Indexes QuickBite Operations & Policy Handbook into ChromaDB.",
    )

    if include_demo_pdf:
        if not HANDBOOK_PDF_FILE.exists():
            seed_handbook_pdf(HANDBOOK_PDF_FILE)
        doc_rag.index_pdf(HANDBOOK_PDF_FILE, source_name=HANDBOOK_PDF_FILE.name)
    else:
        doc_rag.remove_document(HANDBOOK_PDF_FILE.name)

    sidebar_pdfs = st.file_uploader(
        "Quick-upload PDFs",
        type=["pdf"],
        accept_multiple_files=True,
        key="sidebar_pdf_uploader",
    )
    if sidebar_pdfs:
        for msg in _index_uploaded_pdfs(sidebar_pdfs, doc_rag, embedding_mode):
            st.success(msg)

    doc_top_k = st.slider("Document RAG Top-K excerpts", min_value=1, max_value=8, value=4)

    # -----------------------------------------------------------------------
    # Routing control & clear chat
    # -----------------------------------------------------------------------
    st.divider()
    routing_mode = st.radio(
        "🧭 Query Routing",
        [
            "Auto (SQL / PDF / Hybrid)",
            "Force SQL",
            "Force Documents (PDF)",
            "Force Hybrid (SQL + PDF)",
        ],
        index=0,
    )

    if st.button("🗑️ Clear chat history", width="stretch"):
        st.session_state.chat_history = []
        st.rerun()


# Refresh indexed docs list after sidebar + before main tabs
indexed_docs = doc_rag.list_documents()
has_db = bool(st.session_state.db_path and Path(st.session_state.db_path).exists())
has_docs = len(indexed_docs) > 0


# ---------------------------------------------------------------------------
# Main Header & 3 Tabs
# ---------------------------------------------------------------------------
st.markdown("# 💬 N2SQL — SQL + PDF Document RAG")
st.markdown(
    "Query **SQLite databases** (with ChromaDB Schema RAG) and **PDF documents** "
    "(with file & page citations) from one unified workspace."
)

tab_chat, tab_docs, tab_eval = st.tabs(
    [
        "💬 Chat (SQL + PDFs)",
        f"📄 Documents ({len(indexed_docs)} PDF{'s' if len(indexed_docs) != 1 else ''})",
        "📊 Evaluation (30 Questions)",
    ]
)


# ---------------------------------------------------------------------------
# TAB 1: Unified Chat (SQL + PDF Document RAG + Hybrid)
# ---------------------------------------------------------------------------
with tab_chat:
    # Active knowledge sources bar so both SQL & PDFs are immediately visible
    s_col1, s_col2 = st.columns(2)
    with s_col1:
        if has_db:
            st.info(f"🗄️ **SQL Active:** {db_source} ({len(table_meta)} table{'s' if len(table_meta) != 1 else ''})")
        else:
            st.caption("🗄️ **SQL:** Disabled (PDF-only mode)")
    with s_col2:
        if has_docs:
            total_pages = sum(d["page_count"] for d in indexed_docs)
            doc_list_str = ", ".join(f"`{d['source']}`" for d in indexed_docs[:3])
            extra = f" +{len(indexed_docs) - 3} more" if len(indexed_docs) > 3 else ""
            st.success(f"📄 **PDFs Active ({total_pages} pages):** {doc_list_str}{extra}")
        else:
            st.warning("📄 **No PDFs indexed yet** — upload PDFs in the **📄 Documents** tab or sidebar.")

    if not has_db and not has_docs:
        st.warning("Load a SQL database or upload a PDF to get started.")
    else:
        if not api_key:
            st.caption(
                "ℹ️ No Gemini API key entered: **PDF semantic retrieval** works offline right now "
                "(returning exact matching pages & snippets). Add a Gemini API key in the sidebar "
                "to enable **SQL generation** and **AI answer synthesis**."
            )

        client = create_client(api_key) if api_key else None
        all_table_names = [t["name"] for t in table_meta]
        doc_names = [d["source"] for d in indexed_docs]

        # Example prompt buttons on empty chat
        if not st.session_state.chat_history:
            if not has_db:
                examples = PDF_ONLY_EXAMPLES
            elif db_source == "Enterprise Demo (10 tables)":
                examples = ENTERPRISE_EXAMPLES
            else:
                examples = SURVEY_EXAMPLES

            st.markdown("**Try an example question:**")
            cols = st.columns(2)
            for i, (tag, ex_q) in enumerate(examples):
                if cols[i % 2].button(f"{tag} · {ex_q}", key=f"ex_{i}", width="stretch"):
                    st.session_state.pending_question = ex_q
                    st.rerun()

        # Replay chat history
        for idx, entry in enumerate(st.session_state.chat_history):
            with st.chat_message("user"):
                st.markdown(entry["question"])
            with st.chat_message("assistant"):
                _render_result_block(entry, idx)

        typed_q = st.chat_input("Ask a question about your SQL database or PDF documents...")
        question = typed_q or st.session_state.pop("pending_question", None)

        if question:
            with st.chat_message("user"):
                st.markdown(question)

            with st.chat_message("assistant"):
                # Step 0: Route question
                if routing_mode == "Force SQL":
                    decision = RouteDecision(
                        route="sql",
                        confidence=1.0,
                        reason="Manually forced to SQL mode.",
                        method="forced",
                    )
                elif routing_mode == "Force Documents (PDF)":
                    decision = RouteDecision(
                        route="document",
                        confidence=1.0,
                        reason="Manually forced to PDF Document RAG mode.",
                        method="forced",
                    )
                elif routing_mode == "Force Hybrid (SQL + PDF)":
                    decision = RouteDecision(
                        route="hybrid",
                        confidence=1.0,
                        reason="Manually forced to Hybrid SQL + PDF mode.",
                        method="forced",
                    )
                else:
                    with st.spinner("Routing question..."):
                        decision = route_question(
                            question,
                            has_database=has_db,
                            has_documents=has_docs,
                            table_names=all_table_names,
                            document_names=doc_names,
                            client=client,
                            model=selected_model,
                            use_llm=client is not None,
                            allow_hybrid=True,
                        )

                entry: dict = {
                    "question": question,
                    "route": decision.route,
                    "route_confidence": decision.confidence,
                    "route_reason": decision.reason,
                    "sql": "",
                    "data": None,
                    "rag_tables": None,
                    "token_savings_pct": None,
                    "explanation": None,
                    "explanation_warning": None,
                    "answer": None,
                    "citations": None,
                    "error": None,
                }

                # Retrieve PDF excerpts for both 'document' and 'hybrid' routes
                retrieved_chunks = []
                doc_excerpts_text = ""
                if decision.route in ("document", "hybrid"):
                    if not has_docs:
                        if decision.route == "document":
                            entry["error"] = "No PDF documents are indexed. Upload a PDF in the Documents tab."
                    else:
                        with st.spinner("Searching PDF vector index..."):
                            retrieved_chunks = doc_rag.retrieve(question, top_k=doc_top_k)
                            entry["citations"] = [
                                {
                                    "source": c.source,
                                    "page": c.page,
                                    "score": c.score,
                                    "text": c.text,
                                }
                                for c in retrieved_chunks
                            ]
                            doc_excerpts_text = "\n\n".join(
                                f"[Source: {c.source}, Page {c.page}]\n{c.text}"
                                for c in retrieved_chunks
                            )

                if decision.route == "document" and not entry["error"]:
                    if client is None:
                        entry["answer"] = (
                            "Showing the top matching PDF excerpts below (offline semantic search). "
                            "Add a Google Gemini API key in the sidebar for a synthesized AI answer."
                        )
                    else:
                        with st.spinner("Synthesizing grounded answer from PDF excerpts..."):
                            try:
                                entry["answer"] = doc_rag.answer_question(
                                    question,
                                    retrieved_chunks,
                                    client=client,
                                    model=selected_model,
                                )
                            except Exception as err:
                                entry["error"] = f"Document answer synthesis failed: {err}"

                elif decision.route in ("sql", "hybrid") and not entry["error"]:
                    if not has_db:
                        entry["error"] = "No SQL database is currently loaded."
                    elif client is None:
                        entry["error"] = (
                            "A Google Gemini API key is required to generate SQL queries. "
                            "Enter your key in the sidebar (or switch to PDF-only search)."
                        )
                    else:
                        db_path = st.session_state.db_path
                        prompt_schema = full_schema
                        prompt_samples = full_samples

                        if use_schema_rag and schema_rag is not None and len(all_table_names) > 1:
                            matches = schema_rag.retrieve_tables(question, top_k=schema_top_k)
                            selected_tables = [m.table_name for m in matches]
                            prompt_schema, prompt_samples = schema_rag.build_filtered_context(
                                db_path, selected_tables
                            )
                            full_tokens = estimate_tokens(full_schema + "\n" + full_samples)
                            rag_tokens = estimate_tokens(prompt_schema + "\n" + prompt_samples)
                            entry["rag_tables"] = [
                                {"table_name": m.table_name, "score": m.score}
                                for m in matches
                            ]
                            entry["token_savings_pct"] = round(
                                max(0.0, (1.0 - rag_tokens / max(full_tokens, 1)) * 100.0), 1
                            )

                        # For hybrid questions, supply retrieved PDF rules as context for SQL thresholds
                        sql_question = question
                        if decision.route == "hybrid" and doc_excerpts_text:
                            sql_question = (
                                f"{question}\n\n"
                                "Use any policy thresholds, targets, or rules from these PDF excerpts "
                                f"when constructing the SQL WHERE/HAVING filters:\n{doc_excerpts_text}"
                            )

                        with st.spinner("Generating SQL query..."):
                            try:
                                sql_history = [
                                    h
                                    for h in st.session_state.chat_history
                                    if h.get("route") in ("sql", "hybrid")
                                ]
                                entry["sql"] = natural_language_to_sql(
                                    sql_question,
                                    prompt_schema,
                                    prompt_samples,
                                    client=client,
                                    model=selected_model,
                                    history=sql_history,
                                )
                            except Exception as err:
                                entry["error"] = f"Failed to generate SQL: {err}"

                        if not entry["error"]:
                            with st.spinner("Running read-only SQL query..."):
                                try:
                                    entry["data"] = run_query(entry["sql"], db_path)
                                except ReadOnlyQueryError as err:
                                    entry["error"] = f"Blocked unsafe query: {err}"
                                except Exception as err:
                                    entry["error"] = f"Query execution failed: {err}"

                        if not entry["error"] and entry["data"] is not None:
                            with st.spinner("Summarizing results..."):
                                try:
                                    df = entry["data"]
                                    preview = (
                                        df.head(20).to_string(index=False)
                                        if not df.empty
                                        else "(0 rows returned)"
                                    )
                                    entry["explanation"] = explain_results(
                                        question,
                                        entry["sql"],
                                        preview,
                                        total_rows=len(df),
                                        doc_context=doc_excerpts_text or None,
                                        client=client,
                                        model=selected_model,
                                    )
                                except Exception as err:
                                    entry["explanation_warning"] = (
                                        f"Could not generate explanation: {err}"
                                    )

                idx = len(st.session_state.chat_history)
                st.session_state.chat_history.append(entry)
                _render_result_block(entry, idx)


# ---------------------------------------------------------------------------
# TAB 2: Dedicated PDF Document Library, Upload, Page Viewer & Direct Search
# ---------------------------------------------------------------------------
with tab_docs:
    st.markdown("### 📄 PDF Document Library & Semantic Search")
    st.markdown(
        "Upload your own PDFs here, browse extracted pages, and search directly with exact "
        "**file & page citations** — works even without an API key (add a Gemini key for AI synthesis)."
    )

    main_pdfs = st.file_uploader(
        "Upload one or more PDF files to index into ChromaDB",
        type=["pdf"],
        accept_multiple_files=True,
        key="main_pdf_uploader",
    )
    if main_pdfs:
        msgs = _index_uploaded_pdfs(main_pdfs, doc_rag, embedding_mode)
        for m in msgs:
            st.success(m)
        if msgs:
            indexed_docs = doc_rag.list_documents()

    st.divider()

    # Instant Semantic PDF Search box
    st.markdown("#### 🔎 Search Indexed PDFs")
    search_col1, search_col2 = st.columns([3, 1])
    with search_col1:
        pdf_query = st.text_input(
            "Ask or search across your PDF documents",
            placeholder="e.g., What is the refund eligibility window and manager approval limit?",
            key="direct_pdf_search",
        )
    with search_col2:
        filter_options = ["All PDFs"] + [d["source"] for d in indexed_docs]
        selected_source = st.selectbox("Filter by PDF", options=filter_options)

    if pdf_query:
        if not indexed_docs:
            st.warning("Upload a PDF above or enable the Demo Handbook PDF first.")
        else:
            source_filter = None if selected_source == "All PDFs" else selected_source
            hits = doc_rag.retrieve(pdf_query, top_k=doc_top_k, source_filter=source_filter)
            if not hits:
                st.info("No matching excerpts found.")
            else:
                if api_key:
                    with st.spinner("Generating cited answer from PDFs..."):
                        try:
                            client = create_client(api_key)
                            ai_answer = doc_rag.answer_question(
                                pdf_query, hits, client=client, model=selected_model
                            )
                            st.markdown(f"**💡 {ai_answer}**")
                        except Exception as err:
                            st.warning(f"Could not synthesize AI answer: {err}")
                else:
                    st.caption(
                        "Showing top ChromaDB semantic matches below (add a Gemini API key in the sidebar for an AI summary)."
                    )

                for rank, chunk in enumerate(hits, start=1):
                    with st.container(border=True):
                        st.markdown(
                            f"**#{rank} · 📄 {chunk.source} — Page {chunk.page}** "
                            f"*(relevance: {chunk.score:.2f})*"
                        )
                        st.write(chunk.text)

    st.divider()

    # Indexed PDF Library & Page Previewer
    st.markdown(f"#### 📚 Indexed PDFs ({len(indexed_docs)})")
    if not indexed_docs:
        st.info("No PDFs currently indexed. Upload a PDF above or toggle the Demo Handbook in the sidebar.")
    else:
        for d in indexed_docs:
            src = d["source"]
            c_info, c_rm = st.columns([4, 1])
            with c_info:
                st.markdown(
                    f"**📄 `{src}`** — {d['page_count']} page{'s' if d['page_count'] != 1 else ''}, "
                    f"{d['chunk_count']} vector chunk{'s' if d['chunk_count'] != 1 else ''}"
                )
            with c_rm:
                if st.button("🗑️ Remove", key=f"rm_pdf_{src}", width="stretch"):
                    doc_rag.remove_document(src)
                    if src == HANDBOOK_PDF_FILE.name:
                        st.session_state.include_demo_pdf = False
                    st.rerun()

            with st.expander(f"Preview pages of `{src}`", expanded=False):
                pages = doc_rag.get_document_pages(src)
                if pages:
                    page_nums = [p for p, _ in pages]
                    chosen_page = st.selectbox(
                        "Select page",
                        options=page_nums,
                        format_func=lambda p: f"Page {p}",
                        key=f"preview_page_{src}",
                    )
                    page_text = dict(pages).get(chosen_page, "")
                    st.text_area(
                        f"{src} — Page {chosen_page}",
                        value=page_text,
                        height=220,
                        disabled=True,
                        key=f"preview_text_{src}_{chosen_page}",
                    )


# ---------------------------------------------------------------------------
# TAB 3: Evaluation Dashboard (30 Test Questions)
# ---------------------------------------------------------------------------
with tab_eval:
    st.markdown("### 📊 30-Question Benchmark: Schema RAG vs No-RAG & Document Page Retrieval")
    st.markdown(
        "Evaluates **15 SQL questions** across the 10-table enterprise database (comparing "
        "**With Schema RAG** vs **Without Schema RAG** plus prompt token savings) and "
        "**15 PDF questions** across the 8-page operations handbook (measuring **Page Hit@1**, "
        "**Page Hit@K**, and **MRR**), plus **Router Accuracy** across all 30 questions."
    )

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        run_offline = st.button(
            "⚡ Run Retrieval & Router Eval (30 Qs · Instant & Free)",
            width="stretch",
        )
    with col_btn2:
        run_live = st.button(
            "🚀 Run Full Live Gemini Eval (30 Qs · SQL With vs Without RAG)",
            type="primary",
            disabled=not api_key,
            width="stretch",
            help="Requires a Gemini API key in the sidebar.",
        )

    if run_offline or run_live:
        progress_bar = st.progress(0, text="Starting 30-question benchmark...")

        def _on_progress(done: int, total: int, qid: str) -> None:
            progress_bar.progress(done / total, text=f"Evaluating {qid} ({done}/{total})...")

        try:
            report = run_evaluation(
                mode="full" if run_live else "retrieval_only",
                api_key=api_key or None,
                model=selected_model,
                embedding_mode=embedding_mode,
                schema_top_k=schema_top_k,
                doc_top_k=3,
                progress_callback=_on_progress,
            )
            st.session_state.eval_report = report
            progress_bar.empty()
            st.success(f"Completed 30-question evaluation ({report['mode']} mode).")
        except Exception as err:
            progress_bar.empty()
            st.error(f"Evaluation failed: {err}")

    report = st.session_state.eval_report
    if not report:
        st.info("Click a button above to run the 30-question benchmark.")
    else:
        s = report["summary"]
        st.caption(
            f"Last run: `{report['timestamp']}` · Mode: **{report['mode']}** · "
            f"Embeddings: `{report['embedding_mode']}` · Schema Top-K: `{report['schema_top_k']}`"
        )

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("🧭 Router Accuracy", f"{s['router_accuracy_pct']}%")
        k2.metric(f"🔎 Schema Recall@{report['schema_top_k']}", f"{s['schema_table_recall_pct']}%")
        k3.metric("📉 Schema Tokens Saved", f"{s['avg_prompt_token_savings_pct']}%")
        k4.metric("📄 Doc Page Hit@1", f"{s['doc_page_hit_at_1_pct']}%")
        k5.metric(f"📄 Doc Page Hit@{report['doc_top_k']}", f"{s['doc_page_hit_at_k_pct']}%")

        if s["sql_accuracy_with_rag_pct"] is not None:
            st.divider()
            st.markdown("#### ⚔️ Live SQL Accuracy: With Schema RAG vs Without Schema RAG")
            c1, c2, c3 = st.columns(3)
            delta = round(
                s["sql_accuracy_with_rag_pct"] - s["sql_accuracy_without_rag_pct"], 1
            )
            c1.metric(
                "SQL Accuracy WITH Schema RAG",
                f"{s['sql_accuracy_with_rag_pct']}%",
                delta=f"{delta:+.1f}% vs No-RAG",
            )
            c2.metric("SQL Accuracy WITHOUT Schema RAG", f"{s['sql_accuracy_without_rag_pct']}%")
            c3.metric("Grounded Doc Answer Accuracy", f"{s['doc_answer_accuracy_pct']}%")

            chart_df = pd.DataFrame(
                {
                    "Metric": [
                        "SQL Acc (With RAG)",
                        "SQL Acc (Without RAG)",
                        "Router Accuracy",
                        "Doc Page Hit@1",
                        "Doc Answer Acc",
                    ],
                    "Score (%)": [
                        s["sql_accuracy_with_rag_pct"],
                        s["sql_accuracy_without_rag_pct"],
                        s["router_accuracy_pct"],
                        s["doc_page_hit_at_1_pct"],
                        s["doc_answer_accuracy_pct"],
                    ],
                }
            ).set_index("Metric")
            st.bar_chart(chart_df, width="stretch")
        else:
            st.info(
                "Run **Full Live Gemini Eval** (with your API key) to also measure live "
                "**SQL Accuracy With RAG vs Without RAG** and **Grounded Document Answer Accuracy**."
            )
            chart_df = pd.DataFrame(
                {
                    "Metric": [
                        "Router Accuracy",
                        f"Schema Recall@{report['schema_top_k']}",
                        "Schema Token Savings",
                        "Doc Page Hit@1",
                        f"Doc Page Hit@{report['doc_top_k']}",
                    ],
                    "Score (%)": [
                        s["router_accuracy_pct"],
                        s["schema_table_recall_pct"],
                        s["avg_prompt_token_savings_pct"],
                        s["doc_page_hit_at_1_pct"],
                        s["doc_page_hit_at_k_pct"],
                    ],
                }
            ).set_index("Metric")
            st.bar_chart(chart_df, width="stretch")

        st.divider()
        sub_sql, sub_doc = st.tabs(["🗄️ SQL Questions (15)", "📄 Document Questions (15)"])

        with sub_sql:
            sql_rows = [r for r in report["results"] if r["category"] == "sql"]
            sql_table = pd.DataFrame(
                [
                    {
                        "ID": r["id"],
                        "Difficulty": r["difficulty"],
                        "Question": r["question"],
                        "Route": "✅" if r["route_correct"] else f"❌ ({r['predicted_route']})",
                        "Expected Tables": ", ".join(r["expected_tables"]),
                        "Retrieved Tables": ", ".join(r["retrieved_tables"]),
                        "Recall": f"{int(r['table_recall'] * 100)}%",
                        "Tokens Saved": f"{r['token_savings_pct']}%",
                        "SQL (RAG)": (
                            "—"
                            if r["sql_with_rag_correct"] is None
                            else ("✅" if r["sql_with_rag_correct"] else "❌")
                        ),
                        "SQL (No RAG)": (
                            "—"
                            if r["sql_without_rag_correct"] is None
                            else ("✅" if r["sql_without_rag_correct"] else "❌")
                        ),
                    }
                    for r in sql_rows
                ]
            )
            st.dataframe(sql_table, width="stretch", hide_index=True)

        with sub_doc:
            doc_rows = [r for r in report["results"] if r["category"] == "document"]
            doc_table = pd.DataFrame(
                [
                    {
                        "ID": r["id"],
                        "Difficulty": r["difficulty"],
                        "Question": r["question"],
                        "Route": "✅" if r["route_correct"] else f"❌ ({r['predicted_route']})",
                        "Expected Page": f"{r['expected_file']} p.{r['expected_page']}",
                        "Top Retrieved": ", ".join(r["retrieved_sources"]),
                        "Hit@1": "✅" if r["page_hit_at_1"] else "❌",
                        f"Hit@{report['doc_top_k']}": "✅" if r["page_hit_at_k"] else "❌",
                        "Answer Acc": (
                            "—"
                            if r["answer_keyword_hit"] is None
                            else ("✅" if r["answer_keyword_hit"] else "❌")
                        ),
                    }
                    for r in doc_rows
                ]
            )
            st.dataframe(doc_table, width="stretch", hide_index=True)
