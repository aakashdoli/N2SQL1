"""Schema RAG: index SQLite table metadata in ChromaDB and retrieve relevant tables."""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction

from src.database import (
    DB_DIR,
    get_row_count,
    get_sample_rows,
    get_table_names,
    get_table_schema,
)
from src.rag.embeddings import LocalSemanticEmbeddingFunction

CHROMA_DIR = DB_DIR / "chroma_db"


@dataclass(frozen=True)
class TableMatch:
    """A table retrieved by Schema RAG along with its relevance score."""

    table_name: str
    score: float
    description: str
    row_count: int
    columns: tuple[str, ...]


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 characters per token) for prompt savings metrics."""
    return max(1, (len(text) + 3) // 4) if text else 0


def _get_foreign_keys(db_path: str, table_name: str) -> list[dict[str, str]]:
    """Read foreign key definitions for a SQLite table."""
    resolved = Path(db_path).resolve()
    uri = f"{resolved.as_uri()}?mode=ro"
    quoted = '"' + table_name.replace('"', '""') + '"'
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(f"PRAGMA foreign_key_list({quoted})").fetchall()
        return [
            {"from_col": r["from"], "to_table": r["table"], "to_col": r["to"]}
            for r in rows
        ]
    finally:
        conn.close()


def _humanize(identifier: str) -> str:
    """Convert snake_case identifiers into space-separated words for better retrieval."""
    return identifier.replace("_", " ").strip()


def build_table_document(
    db_path: str,
    table_name: str,
    description: str | None = None,
) -> tuple[str, dict]:
    """Build a rich text representation and metadata dict for a single SQLite table."""
    cols = get_table_schema(db_path, table_name)
    count = get_row_count(db_path, table_name)
    sample_df = get_sample_rows(db_path, table_name, n=3)

    col_names = [c["name"] for c in cols]
    col_desc = ", ".join(f"{c['name']} ({c['type'] or 'ANY'})" for c in cols)
    human_cols = ", ".join(_humanize(c["name"]) for c in cols)

    lines = [
        f"Table: {table_name} ({_humanize(table_name)})",
        f"Row count: {count}",
    ]
    if description:
        lines.append(f"Description: {description}")
    lines.append(f"Columns: {col_desc}")
    lines.append(f"Fields: {human_cols}")

    # Include compact categorical sample values to improve semantic retrieval
    if not sample_df.empty:
        sample_snippets: list[str] = []
        for col in col_names[:10]:
            vals = [str(v) for v in sample_df[col].dropna().unique()[:3]]
            if vals:
                sample_snippets.append(f"{col}: {', '.join(vals)}")
        if sample_snippets:
            lines.append("Sample values: " + "; ".join(sample_snippets))

    doc_text = "\n".join(lines)
    meta = {
        "table_name": table_name,
        "row_count": count,
        "columns": ",".join(col_names),
        "description": description or f"Table {table_name} with columns {human_cols}",
    }
    return doc_text, meta


class SchemaRAG:
    """ChromaDB-backed Schema RAG for selecting relevant SQL tables per question."""

    def __init__(
        self,
        *,
        persist_dir: Path | str | None = None,
        embedding_function: EmbeddingFunction[Documents] | None = None,
        collection_prefix: str = "schema_rag",
    ) -> None:
        self._ef = embedding_function or LocalSemanticEmbeddingFunction()
        self._prefix = collection_prefix
        if persist_dir is not None:
            Path(persist_dir).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(persist_dir))
        else:
            self._client = chromadb.EphemeralClient()
        self._collection = None
        self._indexed_db_path: str | None = None

    def _collection_name_for(self, db_path: str) -> str:
        resolved = str(Path(db_path).resolve())
        digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:12]
        ef_name = self._ef.name()[:16]
        return f"{self._prefix}_{digest}_{ef_name}"

    def index_database(
        self,
        db_path: str,
        table_descriptions: dict[str, str] | None = None,
    ) -> int:
        """Index every table in a SQLite database into ChromaDB.

        Returns:
            Number of tables indexed.
        """
        tables = get_table_names(db_path)
        col_name = self._collection_name_for(db_path)

        # Recreate collection cleanly so stale tables are never retained
        try:
            self._client.delete_collection(name=col_name)
        except Exception:
            pass

        self._collection = self._client.create_collection(
            name=col_name,
            embedding_function=self._ef,
            metadata={"hnsw:space": "cosine"},
        )
        self._indexed_db_path = db_path

        if not tables:
            return 0

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict] = []

        desc_map = table_descriptions or {}
        for table in tables:
            doc_text, meta = build_table_document(
                db_path, table, description=desc_map.get(table)
            )
            ids.append(table)
            documents.append(doc_text)
            metadatas.append(meta)

        self._collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        return len(tables)

    def retrieve_tables(self, question: str, top_k: int = 3) -> list[TableMatch]:
        """Search ChromaDB for the top-k tables most relevant to the question."""
        if self._collection is None:
            raise RuntimeError("No database indexed yet. Call index_database() first.")

        total = self._collection.count()
        if total == 0:
            return []

        n_results = max(1, min(int(top_k), total))
        results = self._collection.query(
            query_texts=[question],
            n_results=n_results,
            include=["metadatas", "distances"],
        )

        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        matches: list[TableMatch] = []
        for meta, dist in zip(metadatas, distances):
            similarity = round(max(0.0, 1.0 - float(dist)), 4)
            cols_raw = str(meta.get("columns", ""))
            cols = tuple(c for c in cols_raw.split(",") if c)
            matches.append(
                TableMatch(
                    table_name=str(meta["table_name"]),
                    score=similarity,
                    description=str(meta.get("description", "")),
                    row_count=int(meta.get("row_count", 0)),
                    columns=cols,
                )
            )
        return matches

    @staticmethod
    def build_filtered_context(
        db_path: str,
        table_names: list[str],
        sample_rows: int = 3,
    ) -> tuple[str, str]:
        """Build schema summary and sample rows ONLY for the selected tables."""
        if not table_names:
            return "No tables selected.", ""

        schema_parts: list[str] = []
        sample_parts: list[str] = []

        for table in table_names:
            cols = get_table_schema(db_path, table)
            count = get_row_count(db_path, table)
            fks = _get_foreign_keys(db_path, table)
            col_list = ", ".join(f"{c['name']} ({c['type']})" for c in cols)
            line = f"Table '{table}' ({count} rows): {col_list}"
            if fks:
                fk_str = ", ".join(
                    f"{fk['from_col']} -> {fk['to_table']}.{fk['to_col']}" for fk in fks
                )
                line += f" | FKs: {fk_str}"
            schema_parts.append(line)

            sample = get_sample_rows(db_path, table, n=sample_rows)
            sample_parts.append(f"Table '{table}':\n{sample.to_string(index=False)}")

        return "\n".join(schema_parts), "\n\n".join(sample_parts)
