"""Tests for AWS Bedrock (Claude via boto3 Converse API & Titan Embeddings)."""

import io
import json
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError, NoCredentialsError

from src.bedrock import (
    DEFAULT_BEDROCK_MODEL,
    BedrockClient,
    has_aws_credentials,
)
from src.llm import explain_results, natural_language_to_sql
from src.rag.doc_rag import DocumentChunk, DocumentRAG
from src.rag.embeddings import BedrockTitanEmbeddingFunction, get_embedding_function
from src.router import route_question


def _make_converse_response(text: str) -> dict:
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"text": text}],
            }
        }
    }


def _make_mock_bedrock(text: str) -> tuple[BedrockClient, MagicMock]:
    runtime = MagicMock()
    runtime.converse.return_value = _make_converse_response(text)
    client = BedrockClient(region_name="us-east-1", runtime_client=runtime)
    return client, runtime


class TestBedrockClient:
    def test_generate_calls_converse_with_system_and_inference_config(self):
        client, runtime = _make_mock_bedrock("SELECT COUNT(*) AS total FROM orders;")
        out = client.generate(
            "Count all orders",
            model=DEFAULT_BEDROCK_MODEL,
            system_instruction="You are a SQL expert.",
            temperature=0.1,
            max_output_tokens=512,
        )
        assert out == "SELECT COUNT(*) AS total FROM orders;"
        runtime.converse.assert_called_once()
        kwargs = runtime.converse.call_args.kwargs
        assert kwargs["modelId"] == DEFAULT_BEDROCK_MODEL
        assert kwargs["system"] == [{"text": "You are a SQL expert."}]
        assert kwargs["messages"] == [{"role": "user", "content": [{"text": "Count all orders"}]}]
        assert kwargs["inferenceConfig"] == {"temperature": 0.1, "maxTokens": 512}

    def test_generate_json_mode_strips_markdown_fences(self):
        client, _ = _make_mock_bedrock('```json\n{"route": "sql", "confidence": 0.95}\n```')
        out = client.generate("Route this", json_mode=True)
        assert json.loads(out) == {"route": "sql", "confidence": 0.95}

    def test_generate_raises_on_empty_content(self):
        runtime = MagicMock()
        runtime.converse.return_value = {"output": {"message": {"content": []}}}
        client = BedrockClient(runtime_client=runtime)
        with pytest.raises(RuntimeError, match="empty response"):
            client.generate("Hello")

    def test_generate_wraps_client_error_cleanly(self):
        runtime = MagicMock()
        runtime.converse.side_effect = ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "Model not enabled"}},
            "Converse",
        )
        client = BedrockClient(runtime_client=runtime)
        with pytest.raises(RuntimeError, match="AccessDeniedException"):
            client.generate("Hello")

    def test_generate_wraps_no_credentials_error(self):
        runtime = MagicMock()
        runtime.converse.side_effect = NoCredentialsError()
        client = BedrockClient(runtime_client=runtime)
        with pytest.raises(RuntimeError, match="AWS credentials not found"):
            client.generate("Hello")

    def test_has_aws_credentials_with_explicit_keys(self):
        assert has_aws_credentials(
            aws_access_key_id="AKIAEXAMPLE",
            aws_secret_access_key="secret",
        ) is True


class TestBedrockTitanEmbeddings:
    def test_embed_text_and_chroma_embedding_function(self):
        runtime = MagicMock()
        payload = json.dumps({"embedding": [0.6, 0.8, 0.0]}).encode("utf-8")
        runtime.invoke_model.side_effect = lambda **_: {"body": io.BytesIO(payload)}
        bedrock = BedrockClient(runtime_client=runtime)

        ef = get_embedding_function("bedrock", bedrock_client=bedrock)
        assert isinstance(ef, BedrockTitanEmbeddingFunction)
        assert ef.name() == "bedrock_titan"

        vecs = ef(["orders table", "customers table"])
        assert len(vecs) == 2
        assert vecs[0].shape == (3,)
        assert runtime.invoke_model.call_count == 2


class TestBedrockEndToEndIntegration:
    def test_natural_language_to_sql_with_bedrock_claude(self):
        client, runtime = _make_mock_bedrock("```sql\nSELECT COUNT(*) AS cnt FROM users\n```")
        sql = natural_language_to_sql(
            "How many users?",
            schema="Table 'users' (3 rows): id (INTEGER), name (TEXT)",
            samples="Table 'users':\nid name\n1 Alice",
            client=client,
            model=DEFAULT_BEDROCK_MODEL,
        )
        assert sql == "SELECT COUNT(*) AS cnt FROM users;"
        assert runtime.converse.call_args.kwargs["modelId"] == DEFAULT_BEDROCK_MODEL

    def test_explain_results_with_bedrock_claude(self):
        client, _ = _make_mock_bedrock("There are 3 users in the table.")
        summary = explain_results(
            "How many users?",
            "SELECT COUNT(*) AS cnt FROM users;",
            "cnt\n3",
            total_rows=1,
            client=client,
            model=DEFAULT_BEDROCK_MODEL,
        )
        assert summary == "There are 3 users in the table."

    def test_document_rag_answer_with_bedrock_claude(self):
        client, _ = _make_mock_bedrock("Shreya Paper")
        chunks = [
            DocumentChunk(
                chunk_id="c1",
                source="receipt.pdf",
                page=1,
                chunk_index=0,
                text="Beneficiary Name: Shreya Paper. Amount: 39646.00",
                score=0.91,
            )
        ]
        answer = DocumentRAG.answer_question(
            "What is the receiver's name?",
            chunks,
            client=client,
            model=DEFAULT_BEDROCK_MODEL,
        )
        assert answer == "Shreya Paper"

    def test_router_with_bedrock_claude(self):
        client, _ = _make_mock_bedrock(
            '{"route": "sql", "confidence": 0.96, "reason": "Aggregates order totals."}'
        )
        decision = route_question(
            "What is the total revenue by region?",
            has_database=True,
            has_documents=True,
            table_names=["orders", "stores"],
            document_names=["policy.pdf"],
            client=client,
            model=DEFAULT_BEDROCK_MODEL,
            use_llm=True,
        )
        assert decision.route == "sql"
        assert decision.confidence == 0.96
        assert decision.method == "llm"
