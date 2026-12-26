"""N2SQL FastAPI REST API for Node.js Dialogflow CX Webhook and Angular Frontend.

Run locally:
    uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.bedrock import (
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
from src.llm import (
    DEFAULT_MODEL,
    create_client,
    explain_results,
    natural_language_to_sql,
)
from src.rag.doc_rag import DocumentRAG
from src.rag.schema_rag import SchemaRAG, estimate_tokens
from src.router import RouteDecision, route_question
from src.seed_enterprise import ENTERPRISE_DB_FILE, TABLE_DESCRIPTIONS, seed_enterprise
from src.seed_pension import PENSION_DB_FILE, PENSION_TABLE_DESCRIPTIONS, seed_pension

load_dotenv()


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------
class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    mode: Literal["auto", "sql", "document", "hybrid"] = "auto"
    provider: Literal["gemini", "bedrock"] = "gemini"
    model: str | None = None
    api_key: str | None = None
    top_k_tables: int = Field(default=3, ge=1, le=10)
    top_k_docs: int = Field(default=4, ge=1, le=8)


class CitationItem(BaseModel):
    source: str
    page: int
    score: float
    text: str


class QueryResponse(BaseModel):
    route: Literal["sql", "document", "hybrid"]
    confidence: float
    reason: str
    answer: str
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    tables_used: list[str] = Field(default_factory=list)
    token_savings_pct: float | None = None
    citations: list[CitationItem] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# In-memory API Service State
# ---------------------------------------------------------------------------
class N2SQLService:
    """Holds active SQLite database, Schema RAG index, and Document RAG store."""

    def __init__(
        self,
        *,
        load_default_db: bool | None = None,
        demo_dataset: str | None = None,
    ) -> None:
        self.db_path: str | None = None
        self.db_label: str = ""
        self.schema_rag = SchemaRAG(persist_dir=None)
        self.doc_rag = DocumentRAG(persist_dir=None, collection_prefix="api_documents")
        self._override_client: Any | None = None

        should_load_demo = (
            load_default_db
            if load_default_db is not None
            else os.getenv("N2SQL_LOAD_DEMO", "false").lower() == "true"
        )
        selected_demo = (
            demo_dataset
            if demo_dataset is not None
            else os.getenv("N2SQL_DEMO", "pension")
        ).strip().lower()

        custom_db = os.getenv("N2SQL_DB_PATH")
        if custom_db and Path(custom_db).is_file():
            self.set_database(custom_db, label=Path(custom_db).name)
        elif should_load_demo:
            if selected_demo == "restaurant":
                if not ENTERPRISE_DB_FILE.exists():
                    seed_enterprise(ENTERPRISE_DB_FILE)
                self.set_database(
                    str(ENTERPRISE_DB_FILE),
                    label="enterprise.db",
                    descriptions=TABLE_DESCRIPTIONS,
                )
            else:
                if not PENSION_DB_FILE.exists():
                    seed_pension(PENSION_DB_FILE)
                self.set_database(
                    str(PENSION_DB_FILE),
                    label="pension.db",
                    descriptions=PENSION_TABLE_DESCRIPTIONS,
                )

    def clear_database(self) -> None:
        self.db_path = None
        self.db_label = ""
        self.schema_rag = SchemaRAG(persist_dir=None)

    def set_database(
        self,
        db_path: str,
        *,
        label: str,
        descriptions: dict[str, str] | None = None,
    ) -> list[str]:
        self.db_path = db_path
        self.db_label = label
        self.schema_rag.index_database(db_path, table_descriptions=descriptions)
        return get_table_names(db_path)

    def get_llm_client(self, provider: str, api_key_override: str | None = None) -> Any | None:
        if self._override_client is not None:
            return self._override_client
        if provider == "bedrock":
            if not has_aws_credentials():
                return None
            return create_bedrock_client(region_name=DEFAULT_BEDROCK_REGION)
        api_key = (api_key_override or os.getenv("GOOGLE_API_KEY", "")).strip()
        if not api_key:
            return None
        return create_client(api_key)

    def get_schema_info(self) -> list[dict[str, Any]]:
        if not self.db_path or not Path(self.db_path).exists():
            return []
        tables = get_table_names(self.db_path)
        return [
            {
                "name": tbl,
                "row_count": get_row_count(self.db_path, tbl),
                "columns": get_table_schema(self.db_path, tbl),
            }
            for tbl in tables
        ]

    def _full_context(self) -> tuple[str, str]:
        assert self.db_path is not None
        full_schema = build_schema_summary(self.db_path)
        tables = get_table_names(self.db_path)
        parts = [
            f"Table '{t}':\n{get_sample_rows(self.db_path, t, n=3).to_string(index=False)}"
            for t in tables
        ]
        return full_schema, "\n\n".join(parts)

    def query(self, req: QueryRequest) -> QueryResponse:
        has_db = bool(self.db_path and Path(self.db_path).exists())
        docs = self.doc_rag.list_documents()
        has_docs = len(docs) > 0

        if not has_db and not has_docs:
            raise HTTPException(
                status_code=400,
                detail="No database or PDF document is loaded. Upload one first.",
            )

        client = self.get_llm_client(req.provider, api_key_override=req.api_key)
        model = req.model or (
            DEFAULT_BEDROCK_MODEL if req.provider == "bedrock" else DEFAULT_MODEL
        )
        all_tables = get_table_names(self.db_path) if has_db and self.db_path else []
        doc_names = [d["source"] for d in docs]

        # 1. Routing
        if req.mode != "auto":
            decision = RouteDecision(
                route=req.mode,
                confidence=1.0,
                reason=f"Explicitly requested {req.mode} mode.",
                method="forced",
            )
        else:
            decision = route_question(
                req.question,
                has_database=has_db,
                has_documents=has_docs,
                table_names=all_tables,
                document_names=doc_names,
                client=client,
                model=model,
                use_llm=client is not None,
                allow_hybrid=True,
            )

        # 2. Retrieve PDF chunks if document or hybrid
        citations: list[CitationItem] = []
        retrieved_chunks = []
        context_chunks = []
        doc_excerpts_text = ""

        if decision.route in ("document", "hybrid"):
            if not has_docs:
                if decision.route == "document":
                    raise HTTPException(
                        status_code=400,
                        detail="No PDF documents are indexed yet.",
                    )
            else:
                retrieved_chunks = self.doc_rag.retrieve(req.question, top_k=req.top_k_docs)
                context_chunks = self.doc_rag.expand_neighbors(retrieved_chunks, window=1)
                citations = [
                    CitationItem(
                        source=c.source,
                        page=c.page,
                        score=c.score,
                        text=c.text,
                    )
                    for c in retrieved_chunks
                ]
                doc_excerpts_text = "\n\n".join(c.text for c in context_chunks)

        if decision.route == "document":
            if client is None:
                top_text = retrieved_chunks[0].text[:350] if retrieved_chunks else "No match found."
                return QueryResponse(
                    route="document",
                    confidence=decision.confidence,
                    reason=decision.reason,
                    answer=top_text,
                    citations=citations,
                )
            answer = self.doc_rag.answer_question(
                req.question, context_chunks, client=client, model=model
            )
            return QueryResponse(
                route="document",
                confidence=decision.confidence,
                reason=decision.reason,
                answer=answer,
                citations=citations,
            )

        # 3. SQL or Hybrid route
        if not has_db or not self.db_path:
            raise HTTPException(status_code=400, detail="No SQL database is loaded.")
        if client is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"LLM credentials not configured for provider '{req.provider}'. "
                    "Set GOOGLE_API_KEY or AWS Bedrock credentials."
                ),
            )

        full_schema, full_samples = self._full_context()
        tables_used = list(all_tables)
        prompt_schema, prompt_samples = full_schema, full_samples
        token_savings_pct: float | None = None

        if len(all_tables) > 1:
            matches = self.schema_rag.retrieve_tables(req.question, top_k=req.top_k_tables)
            tables_used = [m.table_name for m in matches]
            prompt_schema, prompt_samples = self.schema_rag.build_filtered_context(
                self.db_path, tables_used
            )
            full_toks = estimate_tokens(full_schema + "\n" + full_samples)
            rag_toks = estimate_tokens(prompt_schema + "\n" + prompt_samples)
            token_savings_pct = round(max(0.0, (1.0 - rag_toks / max(full_toks, 1)) * 100.0), 1)

        sql_prompt_q = req.question
        if decision.route == "hybrid" and doc_excerpts_text:
            sql_prompt_q = (
                f"{req.question}\n\n"
                f"Use any relevant thresholds or rules from these excerpts:\n{doc_excerpts_text}"
            )

        sql = natural_language_to_sql(
            sql_prompt_q, prompt_schema, prompt_samples, client=client, model=model
        )

        try:
            df = run_query(sql, self.db_path)
        except ReadOnlyQueryError as err:
            raise HTTPException(status_code=400, detail=f"Blocked unsafe SQL: {err}") from err
        except Exception as err:
            raise HTTPException(status_code=422, detail=f"SQL execution error: {err}") from err

        preview = df.head(20).to_string(index=False) if not df.empty else "(0 rows returned)"
        answer = explain_results(
            req.question,
            sql,
            preview,
            total_rows=len(df),
            doc_context=doc_excerpts_text or None,
            client=client,
            model=model,
        )

        # Return up to 50 JSON-serializable rows for chat/UI rendering
        records = df.head(50).where(df.head(50).notna(), None).to_dict(orient="records")
        return QueryResponse(
            route=decision.route,
            confidence=decision.confidence,
            reason=decision.reason,
            answer=answer,
            sql=sql,
            columns=list(df.columns),
            rows=records,
            row_count=len(df),
            tables_used=tables_used,
            token_savings_pct=token_savings_pct,
            citations=citations,
        )


# ---------------------------------------------------------------------------
# FastAPI App Factory
# ---------------------------------------------------------------------------
def create_app(
    *,
    load_default_db: bool | None = None,
    demo_dataset: str | None = None,
) -> FastAPI:
    app = FastAPI(
        title="N2SQL API",
        description="Text-to-SQL (Schema RAG) & PDF Document RAG REST API",
        version="2.0.0",
    )

    allowed_origins = os.getenv("CORS_ORIGINS", "*").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in allowed_origins],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    service = N2SQLService(load_default_db=load_default_db, demo_dataset=demo_dataset)
    app.state.service = service

    @app.get("/health")
    def health() -> dict[str, Any]:
        tables = get_table_names(service.db_path) if service.db_path else []
        return {
            "status": "ok",
            "database": service.db_label or None,
            "tables": tables,
            "documents": service.doc_rag.list_documents(),
        }

    @app.get("/api/schema")
    def schema() -> dict[str, Any]:
        return {
            "database": service.db_label or None,
            "tables": service.get_schema_info(),
        }

    @app.get("/api/documents")
    def list_documents() -> dict[str, Any]:
        return {"documents": service.doc_rag.list_documents()}

    @app.post("/api/documents/upload")
    async def upload_document(
        file: UploadFile = File(...),
        replace: bool = Form(default=True),
    ) -> dict[str, Any]:
        filename = Path(file.filename or "document.pdf").name
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files are supported.")
        payload = await file.read()
        if not payload:
            raise HTTPException(status_code=400, detail="Uploaded PDF is empty.")

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(payload)
            tmp_path = tmp.name

        try:
            if replace:
                service.doc_rag.clear()
            chunks = service.doc_rag.index_pdf(tmp_path, source_name=filename, force=True)
        except Exception as err:
            raise HTTPException(status_code=400, detail=f"Failed to parse PDF: {err}") from err
        finally:
            Path(tmp_path).unlink(missing_ok=True)

        return {"source": filename, "chunks_indexed": chunks, "replaced_previous": replace}

    @app.delete("/api/documents/{source_name}")
    def delete_document(source_name: str) -> dict[str, Any]:
        removed = service.doc_rag.remove_document(Path(source_name).name)
        return {"source": Path(source_name).name, "chunks_removed": removed}

    @app.delete("/api/database")
    def delete_database() -> dict[str, Any]:
        service.clear_database()
        return {"database": None, "tables": []}

    @app.post("/api/database/upload")
    async def upload_database(
        file: UploadFile = File(...),
        table_name: str = Form(default="data"),
    ) -> dict[str, Any]:
        filename = Path(file.filename or "").name
        ext = Path(filename).suffix.lower()
        payload = await file.read()
        if not payload:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        digest = hashlib.sha256(payload).hexdigest()[:8]
        if ext == ".csv":
            try:
                safe_table = validate_table_name(table_name)
            except ValueError as err:
                raise HTTPException(status_code=400, detail=str(err)) from err

            target_db = DB_DIR / f"api_csv_{safe_table}_{digest}.db"
            with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
                tmp.write(payload)
                tmp_path = tmp.name
            try:
                rows = load_csv_to_db(tmp_path, str(target_db), safe_table)
                tables = service.set_database(str(target_db), label=filename)
            except Exception as err:
                target_db.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail=f"Failed to load CSV: {err}") from err
            finally:
                Path(tmp_path).unlink(missing_ok=True)
            return {"database": filename, "tables": tables, "rows_loaded": rows}

        if ext in {".db", ".sqlite", ".sqlite3"}:
            try:
                safe_name = sanitize_db_filename(filename)
            except ValueError as err:
                raise HTTPException(status_code=400, detail=str(err)) from err

            target_db = DB_DIR / f"api_upload_{digest}_{safe_name}"
            target_db.write_bytes(payload)
            if not validate_sqlite_db(str(target_db)):
                target_db.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail="Invalid SQLite database file.")
            tables = service.set_database(str(target_db), label=safe_name)
            return {"database": safe_name, "tables": tables}

        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Upload a .csv, .db, .sqlite, or .sqlite3 file.",
        )

    @app.post("/api/query", response_model=QueryResponse)
    def query(req: QueryRequest) -> QueryResponse:
        return service.query(req)

    return app


app = create_app()
