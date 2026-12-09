"""Tests for ChromaDB-backed Schema RAG and embedding functions."""

import pytest

from src.rag.embeddings import LocalSemanticEmbeddingFunction, get_embedding_function
from src.rag.schema_rag import SchemaRAG, estimate_tokens
from src.seed_enterprise import TABLE_DESCRIPTIONS, seed_enterprise


@pytest.fixture
def enterprise_db(tmp_path):
    db_path = tmp_path / "enterprise.db"
    seed_enterprise(db_path)
    return str(db_path)


def test_local_embedding_is_normalized_and_deterministic():
    ef = LocalSemanticEmbeddingFunction(dim=256)
    v1 = ef(["customers loyalty points"])[0]
    v2 = ef(["customers loyalty points"])[0]
    assert v1.shape == (256,)
    assert (v1 == v2).all()
    assert abs(float((v1 * v1).sum()) - 1.0) < 1e-4


def test_get_embedding_function_local_default():
    ef = get_embedding_function("local")
    assert ef.name() == "local_semantic_hash"


def test_schema_rag_indexes_and_retrieves_relevant_tables(enterprise_db):
    rag = SchemaRAG()
    count = rag.index_database(enterprise_db, table_descriptions=TABLE_DESCRIPTIONS)
    assert count == 10

    # Single-table retrieval
    supplier_hits = rag.retrieve_tables("Which supplier has the highest reliability score?", top_k=2)
    assert supplier_hits[0].table_name == "suppliers"
    assert 0.0 <= supplier_hits[0].score <= 1.0

    # Multi-table JOIN retrieval
    revenue_hits = rag.retrieve_tables(
        "What is the total revenue from completed orders by store region?", top_k=3
    )
    retrieved_names = {m.table_name for m in revenue_hits}
    assert {"orders", "stores"}.issubset(retrieved_names)


def test_schema_rag_filtered_context_reduces_prompt_size(enterprise_db):
    rag = SchemaRAG()
    rag.index_database(enterprise_db, table_descriptions=TABLE_DESCRIPTIONS)

    all_tables = list(TABLE_DESCRIPTIONS.keys())
    full_schema, full_samples = rag.build_filtered_context(enterprise_db, all_tables)
    rag_schema, rag_samples = rag.build_filtered_context(enterprise_db, ["orders", "stores"])

    assert "Table 'orders'" in rag_schema
    assert "Table 'stores'" in rag_schema
    assert "Table 'marketing_campaigns'" not in rag_schema
    assert estimate_tokens(rag_schema + rag_samples) < estimate_tokens(full_schema + full_samples) * 0.5


def test_schema_rag_raises_before_indexing():
    rag = SchemaRAG()
    with pytest.raises(RuntimeError, match="index_database"):
        rag.retrieve_tables("any question")
