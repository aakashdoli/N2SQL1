"""Document RAG: parse PDFs by page, chunk, index in ChromaDB, and answer with citations."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction
from google import genai
from pypdf import PdfReader

from src.bedrock import BedrockClient
from src.llm import DEFAULT_MODEL, create_client, generate_text
from src.rag.embeddings import LocalSemanticEmbeddingFunction


@dataclass(frozen=True)
class DocumentChunk:
    """A retrieved chunk from an indexed PDF document with source & page citation."""

    chunk_id: str
    source: str
    page: int
    chunk_index: int
    text: str
    score: float = 0.0


def extract_pdf_pages(pdf_path: str | Path) -> list[tuple[int, str]]:
    """Extract cleaned text from each page of a PDF file.

    Returns:
        List of (page_number, page_text) tuples (1-indexed page numbers).
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")

    reader = PdfReader(str(path))
    pages: list[tuple[int, str]] = []
    for page_num, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        # Normalize line whitespace while preserving paragraph breaks
        cleaned = re.sub(r"[ \t]+", " ", raw_text)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        if cleaned:
            pages.append((page_num, cleaned))
    return pages


def chunk_page_text(
    text: str,
    chunk_size: int = 950,
    overlap: int = 200,
) -> list[str]:
    """Split a single page's text into overlapping chunks without breaking sentences."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    # Split on paragraph or sentence boundaries
    units = [u.strip() for u in re.split(r"(?:\n\n+|(?<=[.!?])\s+)", cleaned) if u.strip()]
    if not units:
        return [cleaned]

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for unit in units:
        unit_len = len(unit)
        if current and current_len + unit_len + 1 > chunk_size:
            chunks.append(" ".join(current))
            # Retain trailing overlap from previous chunk
            overlap_units: list[str] = []
            overlap_len = 0
            for prev in reversed(current):
                if overlap_len + len(prev) > overlap and overlap_units:
                    break
                overlap_units.insert(0, prev)
                overlap_len += len(prev) + 1
            current = overlap_units
            current_len = sum(len(u) + 1 for u in current)

        current.append(unit)
        current_len += unit_len + 1

    if current:
        final = " ".join(current)
        if not chunks or final != chunks[-1]:
            chunks.append(final)

    return chunks


class DocumentRAG:
    """ChromaDB-backed Document RAG for PDF question answering with page citations."""

    def __init__(
        self,
        *,
        persist_dir: Path | str | None = None,
        embedding_function: EmbeddingFunction[Documents] | None = None,
        collection_prefix: str = "document_rag",
    ) -> None:
        self._ef = embedding_function or LocalSemanticEmbeddingFunction()
        col_name = f"{collection_prefix}_{self._ef.name()[:16]}"
        if persist_dir is not None:
            Path(persist_dir).mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(persist_dir))
        else:
            self._client = chromadb.EphemeralClient()

        self._collection_name = col_name
        self._collection = self._client.get_or_create_collection(
            name=col_name,
            embedding_function=self._ef,
            metadata={"hnsw:space": "cosine"},
        )

    def count(self) -> int:
        """Total number of indexed document chunks."""
        return self._collection.count()

    def index_pdf(
        self,
        pdf_path: str | Path,
        *,
        source_name: str | None = None,
        chunk_size: int = 950,
        overlap: int = 200,
        force: bool = False,
    ) -> int:
        """Parse a PDF page-by-page, chunk it, and store chunks in ChromaDB.

        Returns:
            Number of chunks stored for this PDF.
        """
        path = Path(pdf_path)
        display_name = Path(source_name).name if source_name else path.name
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()[:16]

        # Check if exact same file is already indexed
        existing = self._collection.get(
            where={"source": display_name},
            include=["metadatas"],
        )
        existing_metas = existing.get("metadatas") or []
        if existing_metas and not force:
            if existing_metas[0].get("file_hash") == file_hash:
                return len(existing_metas)

        # Remove any stale chunks for this source filename before re-indexing
        if existing.get("ids"):
            self._collection.delete(ids=existing["ids"])

        pages = extract_pdf_pages(path)
        if not pages:
            raise ValueError(f"No extractable text found in PDF '{display_name}'.")

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict] = []

        for page_num, page_text in pages:
            page_chunks = chunk_page_text(page_text, chunk_size=chunk_size, overlap=overlap)
            for idx, chunk_text in enumerate(page_chunks):
                chunk_id = f"{display_name}:{file_hash}:p{page_num}:c{idx}"
                ids.append(chunk_id)
                documents.append(chunk_text)
                metadatas.append(
                    {
                        "source": display_name,
                        "page": page_num,
                        "chunk_index": idx,
                        "file_hash": file_hash,
                    }
                )

        self._collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        return len(ids)

    def list_documents(self) -> list[dict]:
        """Return summary metadata for every indexed PDF document."""
        if self._collection.count() == 0:
            return []

        data = self._collection.get(include=["metadatas"])
        metas = data.get("metadatas") or []
        by_source: dict[str, dict] = {}

        for meta in metas:
            src = str(meta["source"])
            page = int(meta["page"])
            entry = by_source.setdefault(src, {"source": src, "pages": set(), "chunks": 0})
            entry["pages"].add(page)
            entry["chunks"] += 1

        return [
            {
                "source": src,
                "page_count": len(info["pages"]),
                "chunk_count": info["chunks"],
            }
            for src, info in sorted(by_source.items())
        ]

    def get_document_pages(self, source_name: str) -> list[tuple[int, str]]:
        """Reconstruct indexed text grouped by 1-indexed page number for a PDF."""
        data = self._collection.get(
            where={"source": source_name},
            include=["documents", "metadatas"],
        )
        docs = data.get("documents") or []
        metas = data.get("metadatas") or []
        by_page: dict[int, list[tuple[int, str]]] = {}
        for text, meta in zip(docs, metas):
            page = int(meta["page"])
            chunk_idx = int(meta.get("chunk_index", 0))
            by_page.setdefault(page, []).append((chunk_idx, str(text)))

        result: list[tuple[int, str]] = []
        for page in sorted(by_page):
            ordered = [t for _, t in sorted(by_page[page], key=lambda x: x[0])]
            result.append((page, "\n\n".join(ordered)))
        return result

    def remove_document(self, source_name: str) -> int:
        """Delete all chunks for a given document filename."""
        existing = self._collection.get(where={"source": source_name}, include=[])
        ids = existing.get("ids") or []
        if ids:
            self._collection.delete(ids=ids)
        return len(ids)

    def clear(self) -> None:
        """Remove all indexed documents from the ChromaDB collection."""
        self._client.delete_collection(name=self._collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            embedding_function=self._ef,
            metadata={"hnsw:space": "cosine"},
        )

    def retrieve(
        self,
        question: str,
        top_k: int = 4,
        source_filter: str | None = None,
    ) -> list[DocumentChunk]:
        """Retrieve the most relevant PDF chunks along with file & page metadata."""
        total = self._collection.count()
        if total == 0:
            return []

        n_results = max(1, min(int(top_k), total))
        query_kwargs: dict = {
            "query_texts": [question],
            "n_results": n_results,
            "include": ["documents", "metadatas", "distances"],
        }
        if source_filter:
            query_kwargs["where"] = {"source": source_filter}

        results = self._collection.query(**query_kwargs)
        ids = (results.get("ids") or [[]])[0]
        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        dists = (results.get("distances") or [[]])[0]

        chunks: list[DocumentChunk] = []
        for cid, text, meta, dist in zip(ids, docs, metas, dists):
            similarity = round(max(0.0, 1.0 - float(dist)), 4)
            chunks.append(
                DocumentChunk(
                    chunk_id=str(cid),
                    source=str(meta["source"]),
                    page=int(meta["page"]),
                    chunk_index=int(meta.get("chunk_index", 0)),
                    text=str(text),
                    score=similarity,
                )
            )
        return chunks

    def expand_neighbors(
        self,
        chunks: list[DocumentChunk],
        *,
        window: int = 1,
    ) -> list[DocumentChunk]:
        """Include adjacent chunks on the same page as retrieved matches (window RAG).

        Prevents multi-item sections (e.g. Education or Achievements lists) from being
        cut in half across chunk boundaries while keeping retrieved chunks ranked first.
        """
        if not chunks:
            return []

        seen_ids = {c.chunk_id for c in chunks}
        expanded = list(chunks)

        # Gather neighbor chunks for the top 2 matched pages
        target_pages: list[tuple[str, int, set[int]]] = []
        by_sp: dict[tuple[str, int], set[int]] = {}
        for c in chunks[:3]:
            by_sp.setdefault((c.source, c.page), set()).add(c.chunk_index)
        for (src, page), idxs in by_sp.items():
            wanted: set[int] = set()
            for idx in idxs:
                for delta in range(-window, window + 1):
                    if idx + delta >= 0:
                        wanted.add(idx + delta)
            target_pages.append((src, page, wanted))

        for src, page, wanted_idxs in target_pages:
            # For compact 1-2 page documents (e.g. CVs, receipts, invoices), include all chunks
            # so header metadata (person/company name) and full lists are never missed.
            all_doc_data = self._collection.get(
                where={"source": src},
                include=["documents", "metadatas"],
            )
            doc_ids = all_doc_data.get("ids") or []
            doc_texts = all_doc_data.get("documents") or []
            doc_metas = all_doc_data.get("metadatas") or []

            include_all = len(doc_ids) <= 10
            for cid, text, meta in zip(doc_ids, doc_texts, doc_metas):
                c_page = int(meta["page"])
                c_idx = int(meta.get("chunk_index", 0))
                is_header = c_page == 1 and c_idx == 0
                is_neighbor = c_page == page and c_idx in wanted_idxs
                if cid not in seen_ids and (include_all or is_neighbor or is_header):
                    seen_ids.add(cid)
                    expanded.append(
                        DocumentChunk(
                            chunk_id=str(cid),
                            source=str(meta["source"]),
                            page=c_page,
                            chunk_index=c_idx,
                            text=str(text),
                            score=0.0,
                        )
                    )

        return expanded

    @staticmethod
    def answer_question(
        question: str,
        chunks: list[DocumentChunk],
        *,
        api_key: str | None = None,
        client: genai.Client | BedrockClient | None = None,
        model: str = DEFAULT_MODEL,
    ) -> str:
        """Generate a complete, direct grounded answer from retrieved PDF chunks."""
        if not chunks:
            return "No relevant document excerpts were found to answer this question."

        llm_client = client or create_client(api_key or "")
        # Order excerpts by (source, page, chunk_index) so multi-chunk sections read naturally
        ordered = sorted(chunks, key=lambda c: (c.source, c.page, c.chunk_index))
        excerpts = "\n\n".join(
            f"Excerpt {idx}:\n{c.text}" for idx, c in enumerate(ordered, start=1)
        )

        prompt = (
            f"Question: {question}\n\n"
            f"Document Excerpts:\n{excerpts}\n\n"
            "Instructions:\n"
            "- Answer accurately using ONLY the document excerpts above.\n"
            "- If the question asks for a single fact (e.g., a name, amount, or date), return just that exact value.\n"
            "- If the question asks for a section, list, or multiple items (e.g., education, achievements, "
            "certificates, skills, experience, or rules), list ALL matching items present in the excerpts "
            "using clean bullet points — never drop or skip any matching entry.\n"
            "- Do NOT include filler phrases like 'Based on the provided document' or bracketed filename/page citations.\n"
            "- If the answer is not in the excerpts, say so in one short sentence."
        )

        answer = generate_text(
            llm_client,
            prompt,
            model=model,
            system_instruction=(
                "You are a precise, thorough document QA assistant. Give complete and exact "
                "answers strictly grounded in the excerpts: a single value for single-fact lookups, "
                "or every matching item as concise bullet points for list/section questions. "
                "Never include inline citations, filenames, or filler preambles."
            ),
            temperature=0.1,
            max_output_tokens=600,
        )
        answer = re.sub(r"\s*\[[^\]]*\.pdf[^\]]*\]", "", answer, flags=re.IGNORECASE).strip()
        return answer
