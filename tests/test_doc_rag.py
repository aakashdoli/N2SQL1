"""Tests for PDF Document RAG with ChromaDB and file/page citations."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.rag.doc_rag import DocumentChunk, DocumentRAG, chunk_page_text, extract_pdf_pages
from src.seed_docs import seed_handbook_pdf


@pytest.fixture
def handbook_pdf(tmp_path):
    pdf_path = tmp_path / "company_handbook.pdf"
    return seed_handbook_pdf(pdf_path)


def test_extract_pdf_pages_returns_all_8_pages(handbook_pdf):
    pages = extract_pdf_pages(handbook_pdf)
    assert len(pages) == 8
    assert pages[0][0] == 1
    assert "gross margin target is 62%" in pages[0][1]
    assert pages[7][0] == 8
    assert "72 hours" in pages[7][1]


def test_chunk_page_text_respects_size_and_overlap():
    long_text = " ".join(
        f"Policy sentence number {i} specifies an operational threshold." for i in range(30)
    )
    chunks = chunk_page_text(long_text, chunk_size=300, overlap=80)
    assert len(chunks) >= 3
    # Consecutive chunks should share overlapping content
    assert any(word in chunks[1] for word in chunks[0].split()[-8:])


def test_document_rag_index_retrieve_and_citations(handbook_pdf):
    rag = DocumentRAG()
    num_chunks = rag.index_pdf(handbook_pdf, source_name="company_handbook.pdf")
    assert num_chunks >= 8
    assert rag.count() == num_chunks

    docs = rag.list_documents()
    assert len(docs) == 1
    assert docs[0]["source"] == "company_handbook.pdf"
    assert docs[0]["page_count"] == 8

    # Re-indexing identical PDF should skip duplicates
    rag.index_pdf(handbook_pdf, source_name="company_handbook.pdf")
    assert rag.count() == num_chunks

    # Verify page-accurate retrieval
    refund_hits = rag.retrieve("What is the refund eligibility window and $75 manager approval?", top_k=3)
    assert refund_hits[0].source == "company_handbook.pdf"
    assert refund_hits[0].page == 2

    loyalty_hits = rag.retrieve("When do loyalty reward points expire?", top_k=3)
    assert loyalty_hits[0].page == 3

    # Verify neighbor chunk expansion includes adjacent chunks on same page
    expanded = rag.expand_neighbors(refund_hits[:1], window=1)
    assert len(expanded) >= len(refund_hits[:1])
    assert expanded[0].chunk_id == refund_hits[0].chunk_id

    # Verify page preview reconstruction
    reconstructed = rag.get_document_pages("company_handbook.pdf")
    assert len(reconstructed) == 8
    assert reconstructed[0][0] == 1
    assert "62%" in reconstructed[0][1]

    # Verify removal
    removed = rag.remove_document("company_handbook.pdf")
    assert removed == num_chunks
    assert rag.count() == 0


def test_document_rag_answer_question_mocked_llm():
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(
        text="Within 48 hours of the order timestamp. [company_handbook.pdf, p. 2]"
    )
    chunks = [
        DocumentChunk(
            chunk_id="c1",
            source="company_handbook.pdf",
            page=2,
            chunk_index=0,
            text="Customers may request a full refund within 48 hours of the order timestamp.",
            score=0.88,
        )
    ]
    ans = DocumentRAG.answer_question("What is the refund window?", chunks, client=client)
    assert "48 hours" in ans
    assert "company_handbook.pdf" not in ans
    kwargs = client.models.generate_content.call_args.kwargs
    assert "Excerpt 1:" in kwargs["contents"]
    assert "company_handbook.pdf" not in kwargs["contents"]
