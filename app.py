"""N2SQL — Clean SQL + PDF Document RAG Workspace with 30-Question Benchmark."""

from __future__ import annotations

import hashlib
import html
import os
import re
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.bedrock import (
    BEDROCK_CLAUDE_MODELS,
    BEDROCK_REGIONS,
    DEFAULT_BEDROCK_MODEL,
    DEFAULT_BEDROCK_REGION,
    create_bedrock_client,
    has_aws_credentials,
)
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
from src.rag.schema_rag import SchemaRAG, estimate_tokens
from src.router import RouteDecision, route_question

load_dotenv()

# ---------------------------------------------------------------------------
# Page config & refined modern CSS
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="N2SQL — SQL & Document Intelligence",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    /* Hide Streamlit default chrome & Deploy button */
    #MainMenu, footer, .stDeployButton, [data-testid="stToolbar"] {
        display: none !important;
    }

    /* Tighten top padding for a crisp app feel */
    .block-container {
        padding-top: 1.75rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 1120px;
    }

    /* Sidebar polish */
    section[data-testid="stSidebar"] {
        border-right: 1px solid rgba(148, 163, 184, 0.12);
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 1.25rem !important;
    }

    /* Brand title */
    .brand-title {
        font-size: 1.35rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: #F8FAFC;
        margin: 0;
        line-height: 1.2;
    }
    .brand-sub {
        font-size: 0.78rem;
        color: #94A3B8;
        margin: 0.2rem 0 1rem 0;
    }

    /* Main hero header */
    .hero-title {
        font-size: 1.75rem;
        font-weight: 700;
        letter-spacing: -0.03em;
        color: #F8FAFC;
        margin: 0 0 0.25rem 0;
    }
    .hero-sub {
        font-size: 0.92rem;
        color: #94A3B8;
        margin: 0 0 1.25rem 0;
    }

    /* Status pills */
    .pill-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
        margin: 0.25rem 0 1.15rem 0;
    }
    .pill {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        padding: 0.3rem 0.75rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 500;
        background: rgba(30, 41, 59, 0.9);
        border: 1px solid rgba(148, 163, 184, 0.2);
        color: #E2E8F0;
    }
    .pill-sql {
        border-color: rgba(99, 102, 241, 0.45);
        background: rgba(99, 102, 241, 0.12);
        color: #C7D2FE;
    }
    .pill-doc {
        border-color: rgba(16, 185, 129, 0.45);
        background: rgba(16, 185, 129, 0.12);
        color: #A7F3D0;
    }
    .pill-hybrid {
        border-color: rgba(245, 158, 11, 0.45);
        background: rgba(245, 158, 11, 0.12);
        color: #FDE68A;
    }
    .pill-muted {
        color: #94A3B8;
        border-color: rgba(148, 163, 184, 0.15);
        background: rgba(15, 23, 42, 0.5);
    }

    /* Route & citation metadata badges */
    .meta-strip {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.5rem;
        margin-bottom: 0.65rem;
        font-size: 0.78rem;
        color: #94A3B8;
    }

    /* Document & citation cards */
    .doc-card {
        background: #131926;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 10px;
        padding: 0.9rem 1.05rem;
        margin-bottom: 0.65rem;
    }
    .doc-card-title {
        font-size: 0.92rem;
        font-weight: 600;
        color: #F1F5F9;
        margin-bottom: 0.2rem;
    }
    .doc-card-meta {
        font-size: 0.78rem;
        color: #94A3B8;
    }
    .citation-card {
        background: rgba(15, 23, 42, 0.75);
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-left: 3px solid #10B981;
        border-radius: 8px;
        padding: 0.75rem 0.95rem;
        margin-bottom: 0.55rem;
    }
    .citation-header {
        font-size: 0.8rem;
        font-weight: 600;
        color: #A7F3D0;
        margin-bottom: 0.3rem;
    }
    .citation-body {
        font-size: 0.83rem;
        color: #CBD5E1;
        line-height: 1.5;
    }

    /* Metric cards */
    div[data-testid="stMetric"] {
        background: #131926;
        border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 10px;
        padding: 0.85rem 1rem;
    }

    /* Clean dataframes & tabs */
    .stDataFrame {
        border-radius: 10px;
        overflow: hidden;
        border: 1px solid rgba(148, 163, 184, 0.14);
    }
    button[data-baseweb="tab"] {
        font-size: 0.9rem !important;
        font-weight: 600 !important;
        padding: 0.5rem 1rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Helpers & cached loaders
# ---------------------------------------------------------------------------
def _bytes_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _strip_inline_citations(text: str) -> str:
    """Remove any bracketed PDF filename/page citations from display text."""
    return re.sub(r"\s*\[[^\]]*\.pdf[^\]]*\]", "", text, flags=re.IGNORECASE).strip()


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count:,} {word}"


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
    creds_hash: str,
    api_key: str,
    aws_region: str,
    aws_access_key_id: str,
    aws_secret_access_key: str,
    aws_session_token: str,
) -> SchemaRAG:
    """Create and cache an in-memory ChromaDB SchemaRAG index for the active database."""
    del mtime, creds_hash
    try:
        bedrock_client = (
            create_bedrock_client(
                region_name=aws_region,
                aws_access_key_id=aws_access_key_id or None,
                aws_secret_access_key=aws_secret_access_key or None,
                aws_session_token=aws_session_token or None,
            )
            if embedding_mode == "bedrock"
            else None
        )
        ef = get_embedding_function(
            embedding_mode, api_key=api_key or None, bedrock_client=bedrock_client
        )
        rag = SchemaRAG(persist_dir=None, embedding_function=ef)
        rag.index_database(db_path)
        return rag
    except Exception:
        ef = get_embedding_function("local")
        rag = SchemaRAG(persist_dir=None, embedding_function=ef)
        rag.index_database(db_path)
        return rag


@st.cache_resource(show_spinner=False)
def get_doc_rag(
    embedding_mode: str,
    creds_hash: str,
    api_key: str,
    aws_region: str,
    aws_access_key_id: str,
    aws_secret_access_key: str,
    aws_session_token: str,
) -> DocumentRAG:
    """Create and cache the user-only in-memory ChromaDB DocumentRAG store."""
    del creds_hash
    try:
        bedrock_client = (
            create_bedrock_client(
                region_name=aws_region,
                aws_access_key_id=aws_access_key_id or None,
                aws_secret_access_key=aws_secret_access_key or None,
                aws_session_token=aws_session_token or None,
            )
            if embedding_mode == "bedrock"
            else None
        )
        ef = get_embedding_function(
            embedding_mode, api_key=api_key or None, bedrock_client=bedrock_client
        )
        return DocumentRAG(
            persist_dir=None,
            embedding_function=ef,
            collection_prefix="user_documents",
        )
    except Exception:
        ef = get_embedding_function("local")
        return DocumentRAG(
            persist_dir=None,
            embedding_function=ef,
            collection_prefix="user_documents",
        )


def _index_uploaded_pdfs(
    uploaded_pdfs: list,
    doc_rag: DocumentRAG,
    embedding_mode: str,
) -> list[str]:
    """Index user-uploaded PDF files into ChromaDB, skipping unchanged duplicates."""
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
                messages.append(f"Indexed {pdf_file.name} ({_plural(chunks_added, 'chunk')})")
            except Exception as err:
                st.error(f"Could not index {pdf_file.name}: {err}")
            finally:
                Path(tmp_path).unlink(missing_ok=True)
    return messages


def _render_citations(citations: list[dict], *, expanded: bool = False) -> None:
    """Render clean source citation cards with filename, page, and score."""
    if not citations:
        return
    unique_refs = []
    for c in citations:
        ref = f"{c['source']} p.{c['page']}"
        if ref not in unique_refs:
            unique_refs.append(ref)
    label = f"View source ({', '.join(unique_refs[:3])})"
    with st.expander(label, expanded=expanded):
        for c in citations:
            src = html.escape(str(c["source"]))
            snippet = html.escape(str(c["text"]))
            score_pct = int(round(float(c["score"]) * 100))
            st.markdown(
                f"""
                <div class="citation-card">
                    <div class="citation-header">{src} &middot; Page {c['page']} &middot; {score_pct}% match</div>
                    <div class="citation-body">{snippet}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_result_block(entry: dict, idx: int) -> None:
    """Render an assistant turn cleanly for SQL, Document RAG, or Hybrid."""
    route = entry.get("route", "sql")
    route_reason = html.escape(str(entry.get("route_reason", "")))
    route_conf = entry.get("route_confidence")

    pill_cls = {
        "sql": "pill pill-sql",
        "document": "pill pill-doc",
        "hybrid": "pill pill-hybrid",
    }.get(route, "pill")
    pill_label = {
        "sql": "SQL Query",
        "document": "PDF Document",
        "hybrid": "Hybrid · SQL + PDF",
    }.get(route, route.upper())

    conf_str = f" · {int(route_conf * 100)}%" if route_conf is not None else ""
    title_attr = f' title="{route_reason}"' if route_reason else ""

    rag_html = ""
    rag_tables = entry.get("rag_tables")
    if rag_tables:
        t_names = ", ".join(html.escape(t["table_name"]) for t in rag_tables)
        saved = entry.get("token_savings_pct")
        saved_str = f" ({saved:.0f}% fewer tokens)" if saved is not None else ""
        rag_html = f'<span class="pill pill-muted">Schema RAG: {t_names}{saved_str}</span>'

    st.markdown(
        f'<div class="meta-strip"><span class="{pill_cls}"{title_attr}>{pill_label}{conf_str}</span>{rag_html}</div>',
        unsafe_allow_html=True,
    )

    if entry.get("error"):
        if entry.get("sql"):
            st.code(entry["sql"], language="sql")
        st.error(entry["error"])
        if entry.get("citations"):
            _render_citations(entry["citations"], expanded=False)
        return

    if route in ("sql", "hybrid"):
        if entry.get("explanation"):
            st.markdown(_strip_inline_citations(entry["explanation"]))
        elif entry.get("explanation_warning"):
            st.caption(entry["explanation_warning"])

        if entry.get("sql"):
            with st.expander("View generated SQL", expanded=False):
                st.code(entry["sql"], language="sql")

        df: pd.DataFrame | None = entry.get("data")
        if df is not None:
            st.dataframe(df, width="stretch", hide_index=True)
            row_count = len(df)
            col_cap, col_dl = st.columns([4, 1])
            with col_cap:
                st.caption(f"Returned {_plural(row_count, 'row')}")
            with col_dl:
                if row_count > 0:
                    st.download_button(
                        label="Export CSV",
                        data=df.to_csv(index=False).encode("utf-8"),
                        file_name=f"n2sql_result_{idx + 1}.csv",
                        mime="text/csv",
                        key=f"download_{idx}",
                        width="stretch",
                    )

        if entry.get("citations"):
            _render_citations(entry["citations"], expanded=False)
    else:
        if entry.get("answer"):
            st.markdown(_strip_inline_citations(entry["answer"]))
        if entry.get("citations"):
            _render_citations(entry["citations"], expanded=False)


# ---------------------------------------------------------------------------
# Session state defaults
# ---------------------------------------------------------------------------
st.session_state.setdefault("chat_history", [])
st.session_state.setdefault("db_path", None)
st.session_state.setdefault("uploaded_csv_sig", None)
st.session_state.setdefault("uploaded_db_sig", None)
st.session_state.setdefault("indexed_pdf_sigs", set())
st.session_state.setdefault("eval_report", None)

if st.session_state.eval_report is None:
    st.session_state.eval_report = load_latest_results()


# ---------------------------------------------------------------------------
# Compact, uncluttered sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<p class="brand-title">◆ N2SQL</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="brand-sub">SQL + Document RAG Workspace</p>',
        unsafe_allow_html=True,
    )

    provider_label = st.selectbox(
        "LLM Provider",
        options=["Google Gemini", "AWS Bedrock (Claude)"],
        index=0,
    )
    provider = "bedrock" if provider_label.startswith("AWS Bedrock") else "gemini"

    api_key = ""
    aws_region = DEFAULT_BEDROCK_REGION
    aws_access_key_id = ""
    aws_secret_access_key = ""
    aws_session_token = ""

    if provider == "gemini":
        api_key = st.text_input(
            "Gemini API Key",
            type="password",
            value=os.getenv("GOOGLE_API_KEY", ""),
            placeholder="Paste key from aistudio.google.com",
        )
    else:
        default_reg_idx = (
            BEDROCK_REGIONS.index(DEFAULT_BEDROCK_REGION)
            if DEFAULT_BEDROCK_REGION in BEDROCK_REGIONS
            else 0
        )
        aws_region = st.selectbox(
            "AWS Region",
            options=list(BEDROCK_REGIONS),
            index=default_reg_idx,
        )
        aws_access_key_id = st.text_input(
            "AWS Access Key ID",
            value=os.getenv("AWS_ACCESS_KEY_ID", ""),
            placeholder="Optional if ~/.aws or IAM is configured",
        )
        aws_secret_access_key = st.text_input(
            "AWS Secret Access Key",
            type="password",
            value=os.getenv("AWS_SECRET_ACCESS_KEY", ""),
            placeholder="Optional if ~/.aws or IAM is configured",
        )
        if has_aws_credentials(
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
        ):
            st.caption(f"AWS credentials ready ({aws_region})")
        else:
            st.caption("Enter AWS keys or configure ~/.aws/credentials.")

    st.divider()

    uploaded_sql = st.file_uploader(
        "Upload Database (CSV or SQLite)",
        type=["csv", "db", "sqlite", "sqlite3"],
        help="Upload a CSV file or SQLite .db file to query with SQL.",
    )

    active_db_path: str | None = None
    active_db_label: str = ""

    if uploaded_sql is not None:
        ext = Path(uploaded_sql.name).suffix.lower()
        payload = uploaded_sql.getvalue()
        if ext == ".csv":
            default_tbl = Path(uploaded_sql.name).stem.replace(" ", "_").replace("-", "_")
            raw_table_name = st.text_input("Table name", value=default_tbl or "data")
            try:
                safe_table = validate_table_name(raw_table_name)
            except ValueError as err:
                st.error(str(err))
            else:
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
                    active_db_label = uploaded_sql.name
        else:
            try:
                safe_name = sanitize_db_filename(uploaded_sql.name)
            except ValueError as err:
                st.error(str(err))
            else:
                sig = f"{_bytes_digest(payload)}:{safe_name}"
                target_db = DB_DIR / f"upload_{_bytes_digest(payload)[:8]}_{safe_name}"
                if st.session_state.uploaded_db_sig != sig or not target_db.exists():
                    target_db.write_bytes(payload)
                    if not validate_sqlite_db(str(target_db)):
                        target_db.unlink(missing_ok=True)
                        st.error("Not a valid SQLite database file.")
                    else:
                        st.session_state.uploaded_db_sig = sig
                if target_db.exists():
                    active_db_path = str(target_db)
                    active_db_label = safe_name

    if active_db_path != st.session_state.db_path:
        st.session_state.db_path = active_db_path
        st.session_state.chat_history = []

    # Advanced settings tucked neatly into one expander so sidebar stays minimal
    with st.expander("Advanced Settings", expanded=False):
        if provider == "gemini":
            selected_model = st.selectbox(
                "Model",
                options=list(AVAILABLE_MODELS),
                index=AVAILABLE_MODELS.index(DEFAULT_MODEL),
            )
        else:
            selected_model = st.selectbox(
                "Claude Model (Bedrock)",
                options=list(BEDROCK_CLAUDE_MODELS),
                index=BEDROCK_CLAUDE_MODELS.index(DEFAULT_BEDROCK_MODEL),
            )
            aws_session_token = st.text_input(
                "AWS Session Token (optional)",
                type="password",
                value=os.getenv("AWS_SESSION_TOKEN", ""),
            )

        embed_choice = st.selectbox(
            "Vector Embeddings",
            options=[
                "Local (Fast & Offline)",
                "Gemini Embeddings (API)",
                "AWS Bedrock Titan v2 (API)",
            ],
            index=0,
        )
        use_schema_rag = st.toggle(
            "Schema RAG (ChromaDB)",
            value=True,
            disabled=active_db_path is None,
        )
        schema_top_k = st.slider(
            "Schema Top-K tables",
            min_value=1,
            max_value=10,
            value=3,
            disabled=(not use_schema_rag or active_db_path is None),
        )
        doc_top_k = st.slider("Document Top-K excerpts", min_value=1, max_value=8, value=4)
        routing_mode = st.selectbox(
            "Routing Mode",
            options=[
                "Auto (SQL / PDF / Hybrid)",
                "Force SQL",
                "Force Documents (PDF)",
                "Force Hybrid (SQL + PDF)",
            ],
            index=0,
        )

    has_aws_creds = has_aws_credentials(
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
    )
    has_llm_creds = has_aws_creds if provider == "bedrock" else bool(api_key)

    if embed_choice.startswith("AWS Bedrock") and has_aws_creds:
        embedding_mode = "bedrock"
    elif embed_choice.startswith("Gemini") and api_key:
        embedding_mode = "gemini"
    else:
        embedding_mode = "local"

    creds_sig = f"{provider}:{aws_region}:{api_key}:{aws_access_key_id}"
    creds_hash = _bytes_digest(creds_sig.encode("utf-8"))

    # Load DB metadata & Schema RAG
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
                st.session_state.db_path,
                mtime,
                embedding_mode,
                creds_hash,
                api_key,
                aws_region,
                aws_access_key_id,
                aws_secret_access_key,
                aws_session_token,
            )

        with st.expander(f"Schema ({_plural(len(table_meta), 'table')})", expanded=False):
            for tbl in table_meta:
                st.markdown(f"**{tbl['name']}** · {tbl['count']:,} rows")
                st.caption(", ".join(f"`{c['name']}`" for c in tbl["columns"]))

    # User-only Document RAG (zero preloaded sample PDFs)
    doc_rag = get_doc_rag(
        embedding_mode,
        creds_hash,
        api_key,
        aws_region,
        aws_access_key_id,
        aws_secret_access_key,
        aws_session_token,
    )

    st.divider()
    if st.button("Clear Chat", width="stretch"):
        st.session_state.chat_history = []
        st.rerun()


def _build_active_llm_client():
    """Build the active LLM client (Google Gemini or AWS Bedrock Claude) if configured."""
    if provider == "bedrock":
        if not has_llm_creds:
            return None
        return create_bedrock_client(
            region_name=aws_region,
            aws_access_key_id=aws_access_key_id or None,
            aws_secret_access_key=aws_secret_access_key or None,
            aws_session_token=aws_session_token or None,
        )
    if not api_key:
        return None
    return create_client(api_key)


# ---------------------------------------------------------------------------
# Main Header & Navigation Tabs
# ---------------------------------------------------------------------------
indexed_docs = doc_rag.list_documents()
has_db = bool(st.session_state.db_path and Path(st.session_state.db_path).exists())
has_docs = len(indexed_docs) > 0

st.markdown('<h1 class="hero-title">SQL & Document Assistant</h1>', unsafe_allow_html=True)
st.markdown(
    '<p class="hero-sub">Upload your PDFs or connect a SQLite database — ask questions in plain English with verifiable SQL and page citations.</p>',
    unsafe_allow_html=True,
)

doc_tab_label = f"Documents ({len(indexed_docs)})" if indexed_docs else "Documents"
tab_chat, tab_docs, tab_eval = st.tabs(["Chat", doc_tab_label, "Evaluation"])


# ---------------------------------------------------------------------------
# TAB 1: Unified Chat
# ---------------------------------------------------------------------------
with tab_chat:
    # Compact active sources pill strip (only show actually uploaded sources)
    pills: list[str] = []
    if has_db:
        pills.append(
            f'<span class="pill pill-sql">SQL &middot; {html.escape(active_db_label)} ({_plural(len(table_meta), "table")})</span>'
        )
        pills.append('<span class="pill pill-muted">Read-only SQLite</span>')

    if has_docs:
        total_pages = sum(d["page_count"] for d in indexed_docs)
        doc_names_short = ", ".join(html.escape(d["source"]) for d in indexed_docs[:2])
        more = f" +{len(indexed_docs) - 2}" if len(indexed_docs) > 2 else ""
        pills.append(
            f'<span class="pill pill-doc">PDF &middot; {doc_names_short}{more} ({_plural(total_pages, "page")})</span>'
        )

    if pills:
        st.markdown(f'<div class="pill-row">{"".join(pills)}</div>', unsafe_allow_html=True)

    if not has_db and not has_docs:
        st.info("Upload a PDF in the **Documents** tab or upload a CSV / SQLite file in the sidebar to begin.")
    else:
        if not has_llm_creds:
            cred_hint = (
                "Configure AWS credentials in the sidebar (or ~/.aws/credentials)"
                if provider == "bedrock"
                else "Add a Gemini API key in the sidebar"
            )
            st.caption(
                f"{cred_hint} for SQL generation and AI summaries. "
                "PDF semantic search works offline without credentials."
            )

        client = _build_active_llm_client()
        all_table_names = [t["name"] for t in table_meta]
        doc_names = [d["source"] for d in indexed_docs]

        # Replay conversation history
        for idx, entry in enumerate(st.session_state.chat_history):
            with st.chat_message("user"):
                st.markdown(entry["question"])
            with st.chat_message("assistant"):
                _render_result_block(entry, idx)

        placeholder = (
            "Ask a question about your uploaded PDFs..."
            if (has_docs and not has_db)
            else "Ask a question about your database or uploaded PDFs..."
        )
        question = st.chat_input(placeholder)

        if question:
            with st.chat_message("user"):
                st.markdown(question)

            with st.chat_message("assistant"):
                if routing_mode == "Force SQL":
                    decision = RouteDecision(
                        route="sql",
                        confidence=1.0,
                        reason="Forced to SQL mode.",
                        method="forced",
                    )
                elif routing_mode == "Force Documents (PDF)":
                    decision = RouteDecision(
                        route="document",
                        confidence=1.0,
                        reason="Forced to PDF mode.",
                        method="forced",
                    )
                elif routing_mode == "Force Hybrid (SQL + PDF)":
                    decision = RouteDecision(
                        route="hybrid",
                        confidence=1.0,
                        reason="Forced to Hybrid mode.",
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

                retrieved_chunks = []
                context_chunks = []
                doc_excerpts_text = ""
                if decision.route in ("document", "hybrid"):
                    if not has_docs:
                        if decision.route == "document":
                            entry["error"] = "No PDF uploaded yet. Upload a PDF in the Documents tab first."
                    else:
                        with st.spinner("Searching uploaded PDFs..."):
                            retrieved_chunks = doc_rag.retrieve(question, top_k=doc_top_k)
                            context_chunks = doc_rag.expand_neighbors(retrieved_chunks, window=1)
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
                                for c in context_chunks
                            )

                if decision.route == "document" and not entry["error"]:
                    if client is None:
                        entry["answer"] = (
                            "Top matching excerpts from your uploaded PDFs are shown below. "
                            "Configure your LLM provider in the sidebar for a synthesized AI answer."
                        )
                    else:
                        with st.spinner("Generating answer..."):
                            try:
                                entry["answer"] = doc_rag.answer_question(
                                    question,
                                    context_chunks,
                                    client=client,
                                    model=selected_model,
                                )
                            except Exception as err:
                                entry["error"] = f"Answer generation failed: {err}"

                elif decision.route in ("sql", "hybrid") and not entry["error"]:
                    if not has_db:
                        entry["error"] = "No SQL database selected."
                    elif client is None:
                        entry["error"] = (
                            "Configure your LLM provider credentials in the sidebar to run SQL queries."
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

                        sql_question = question
                        if decision.route == "hybrid" and doc_excerpts_text:
                            sql_question = (
                                f"{question}\n\n"
                                "Use any rules, thresholds, or targets from these PDF excerpts:\n"
                                f"{doc_excerpts_text}"
                            )

                        with st.spinner("Generating SQL..."):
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
                            with st.spinner("Running read-only query..."):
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
                                        f"Could not summarize results: {err}"
                                    )

                idx = len(st.session_state.chat_history)
                st.session_state.chat_history.append(entry)
                _render_result_block(entry, idx)


# ---------------------------------------------------------------------------
# TAB 2: Clean PDF Upload, Library & Direct Q&A (Zero Sample PDFs)
# ---------------------------------------------------------------------------
with tab_docs:
    uploaded_pdfs = st.file_uploader(
        "Upload PDF documents",
        type=["pdf"],
        accept_multiple_files=True,
        key="main_pdf_uploader",
        help="Your PDFs are parsed page-by-page and indexed in ChromaDB. Replacing/removing files clears old chunks automatically.",
    )
    # Always sync ChromaDB strictly with the currently uploaded files so stale docs never linger
    current_upload_names = {f.name for f in (uploaded_pdfs or [])}
    existing_doc_names = {d["source"] for d in doc_rag.list_documents()}
    stale_names = existing_doc_names - current_upload_names
    if stale_names:
        for stale in stale_names:
            doc_rag.remove_document(stale)
        st.session_state.indexed_pdf_sigs = {
            s
            for s in st.session_state.indexed_pdf_sigs
            if not any(f":{stale}:" in s for stale in stale_names)
        }
        st.session_state.chat_history = []

    if uploaded_pdfs:
        msgs = _index_uploaded_pdfs(uploaded_pdfs, doc_rag, embedding_mode)
        if msgs:
            st.session_state.chat_history = []
            for m in msgs:
                st.toast(m)
            st.rerun()

    indexed_docs = doc_rag.list_documents()

    if not indexed_docs:
        st.markdown(
            """
            <div class="doc-card" style="text-align:center; padding: 2rem 1.25rem; margin-top: 0.75rem;">
                <div class="doc-card-title">No documents uploaded yet</div>
                <div class="doc-card-meta">
                    Drop a PDF above to index it into ChromaDB. Once uploaded, you can ask questions
                    directly here or from the <b>Chat</b> tab with exact page citations.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        # Direct Q&A on uploaded PDFs
        st.markdown("#### Ask your documents")
        q_col1, q_col2 = st.columns([3, 1])
        with q_col1:
            pdf_query = st.text_input(
                "Ask a question about your uploaded PDFs",
                placeholder="Type a question about your uploaded document...",
                label_visibility="collapsed",
                key="direct_pdf_search",
            )
        with q_col2:
            filter_options = ["All uploaded PDFs"] + [d["source"] for d in indexed_docs]
            selected_source = st.selectbox(
                "Filter",
                options=filter_options,
                label_visibility="collapsed",
            )

        if pdf_query:
            source_filter = None if selected_source == "All uploaded PDFs" else selected_source
            hits = doc_rag.retrieve(pdf_query, top_k=doc_top_k, source_filter=source_filter)
            if not hits:
                st.info("No matching excerpts found.")
            else:
                active_doc_client = _build_active_llm_client()
                if active_doc_client is not None:
                    with st.spinner("Generating answer..."):
                        try:
                            context_hits = doc_rag.expand_neighbors(hits, window=1)
                            ai_answer = _strip_inline_citations(
                                doc_rag.answer_question(
                                    pdf_query,
                                    context_hits,
                                    client=active_doc_client,
                                    model=selected_model,
                                )
                            )
                            st.markdown(ai_answer)
                        except Exception as err:
                            st.warning(f"Could not synthesize answer: {err}")
                else:
                    st.caption("Showing top semantic matches (configure an LLM provider for an AI summary).")

                _render_citations(
                    [
                        {
                            "source": c.source,
                            "page": c.page,
                            "score": c.score,
                            "text": c.text,
                        }
                        for c in hits
                    ],
                    expanded=not has_llm_creds,
                )

        st.markdown("#### Uploaded Documents")
        for d in indexed_docs:
            src = d["source"]
            c_info, c_rm = st.columns([5, 1])
            with c_info:
                st.markdown(
                    f"""
                    <div class="doc-card">
                        <div class="doc-card-title">{html.escape(src)}</div>
                        <div class="doc-card-meta">{_plural(d['page_count'], 'page')} &middot; {_plural(d['chunk_count'], 'vector chunk')}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_rm:
                st.write("")
                if st.button("Remove", key=f"rm_pdf_{src}", width="stretch"):
                    doc_rag.remove_document(src)
                    st.session_state.indexed_pdf_sigs = {
                        s for s in st.session_state.indexed_pdf_sigs if f":{src}:" not in s
                    }
                    st.rerun()

            with st.expander(f"Preview text · {src}", expanded=False):
                pages = doc_rag.get_document_pages(src)
                if pages:
                    page_nums = [p for p, _ in pages]
                    chosen_page = st.selectbox(
                        "Page",
                        options=page_nums,
                        format_func=lambda p: f"Page {p}",
                        key=f"preview_page_{src}",
                    )
                    st.text_area(
                        f"{src} — Page {chosen_page}",
                        value=dict(pages).get(chosen_page, ""),
                        height=200,
                        disabled=True,
                        label_visibility="collapsed",
                        key=f"preview_text_{src}_{chosen_page}",
                    )


# ---------------------------------------------------------------------------
# TAB 3: 30-Question Evaluation Benchmark
# ---------------------------------------------------------------------------
with tab_eval:
    st.markdown("#### 30-Question Benchmark")
    st.caption(
        "Runs in an isolated test environment (15 SQL questions on a 10-table schema comparing "
        "With Schema RAG vs Without RAG, plus 15 PDF page-retrieval questions)."
    )

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        run_offline = st.button(
            "Run Retrieval & Router Eval (Instant · Free)",
            width="stretch",
        )
    with col_btn2:
        live_btn_label = (
            "Run Full Live Eval · AWS Bedrock Claude (With vs Without RAG)"
            if provider == "bedrock"
            else "Run Full Live Eval · Gemini (With vs Without RAG)"
        )
        run_live = st.button(
            live_btn_label,
            type="primary",
            disabled=not has_llm_creds,
            width="stretch",
        )

    if run_offline or run_live:
        progress_bar = st.progress(0, text="Running 30-question benchmark...")

        def _on_progress(done: int, total: int, qid: str) -> None:
            progress_bar.progress(done / total, text=f"Evaluating {qid} ({done}/{total})...")

        try:
            report = run_evaluation(
                mode="full" if run_live else "retrieval_only",
                provider=provider,
                api_key=api_key or None,
                aws_region=aws_region,
                aws_access_key_id=aws_access_key_id or None,
                aws_secret_access_key=aws_secret_access_key or None,
                aws_session_token=aws_session_token or None,
                model=selected_model,
                embedding_mode=embedding_mode,
                schema_top_k=schema_top_k,
                doc_top_k=3,
                progress_callback=_on_progress,
            )
            st.session_state.eval_report = report
            progress_bar.empty()
            st.toast(f"Benchmark completed ({report['mode']})")
        except Exception as err:
            progress_bar.empty()
            st.error(f"Evaluation failed: {err}")

    report = st.session_state.eval_report
    if not report:
        st.info("Click a button above to run the 30-question benchmark.")
    else:
        s = report["summary"]
        st.caption(
            f"Last run: {report['timestamp']} · Mode: {report['mode']} · "
            f"Embeddings: {report['embedding_mode']} · Schema Top-K: {report['schema_top_k']}"
        )

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Router Accuracy", f"{s['router_accuracy_pct']}%")
        k2.metric(f"Schema Recall@{report['schema_top_k']}", f"{s['schema_table_recall_pct']}%")
        k3.metric("Tokens Saved", f"{s['avg_prompt_token_savings_pct']}%")
        k4.metric("Doc Page Hit@1", f"{s['doc_page_hit_at_1_pct']}%")
        k5.metric(f"Doc Page Hit@{report['doc_top_k']}", f"{s['doc_page_hit_at_k_pct']}%")

        if s["sql_accuracy_with_rag_pct"] is not None:
            st.markdown("##### SQL Execution Accuracy: With Schema RAG vs Without Schema RAG")
            c1, c2, c3 = st.columns(3)
            delta = round(
                s["sql_accuracy_with_rag_pct"] - s["sql_accuracy_without_rag_pct"], 1
            )
            c1.metric(
                "SQL With Schema RAG",
                f"{s['sql_accuracy_with_rag_pct']}%",
                delta=f"{delta:+.1f}% vs No-RAG",
            )
            c2.metric("SQL Without Schema RAG", f"{s['sql_accuracy_without_rag_pct']}%")
            c3.metric("Doc Answer Accuracy", f"{s['doc_answer_accuracy_pct']}%")

            chart_df = pd.DataFrame(
                {
                    "Metric": [
                        "SQL (With RAG)",
                        "SQL (Without RAG)",
                        "Router",
                        "Doc Page Hit@1",
                        "Doc Answer",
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
            chart_df = pd.DataFrame(
                {
                    "Metric": [
                        "Router",
                        f"Schema Recall@{report['schema_top_k']}",
                        "Tokens Saved",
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

        sub_sql, sub_doc = st.tabs(["SQL Questions (15)", "Document Questions (15)"])

        with sub_sql:
            sql_rows = [r for r in report["results"] if r["category"] == "sql"]
            sql_table = pd.DataFrame(
                [
                    {
                        "ID": r["id"],
                        "Difficulty": r["difficulty"],
                        "Question": r["question"],
                        "Route": "Pass" if r["route_correct"] else f"Fail ({r['predicted_route']})",
                        "Expected": ", ".join(r["expected_tables"]),
                        "Retrieved": ", ".join(r["retrieved_tables"]),
                        "Recall": f"{int(r['table_recall'] * 100)}%",
                        "Tokens Saved": f"{r['token_savings_pct']}%",
                        "SQL (RAG)": (
                            "—"
                            if r["sql_with_rag_correct"] is None
                            else ("Pass" if r["sql_with_rag_correct"] else "Fail")
                        ),
                        "SQL (No RAG)": (
                            "—"
                            if r["sql_without_rag_correct"] is None
                            else ("Pass" if r["sql_without_rag_correct"] else "Fail")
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
                        "Route": "Pass" if r["route_correct"] else f"Fail ({r['predicted_route']})",
                        "Expected Page": f"{r['expected_file']} p.{r['expected_page']}",
                        "Top Retrieved": ", ".join(r["retrieved_sources"]),
                        "Hit@1": "Pass" if r["page_hit_at_1"] else "Fail",
                        f"Hit@{report['doc_top_k']}": "Pass" if r["page_hit_at_k"] else "Fail",
                        "Answer": (
                            "—"
                            if r["answer_keyword_hit"] is None
                            else ("Pass" if r["answer_keyword_hit"] else "Fail")
                        ),
                    }
                    for r in doc_rows
                ]
            )
            st.dataframe(doc_table, width="stretch", hide_index=True)
