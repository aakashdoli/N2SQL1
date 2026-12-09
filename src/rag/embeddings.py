"""ChromaDB-compatible embedding functions (Gemini API + deterministic local fallback)."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

import numpy as np
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings, Space
from google import genai
from google.genai import types

from src.bedrock import DEFAULT_BEDROCK_EMBED_MODEL, BedrockClient

DEFAULT_GEMINI_EMBED_MODEL = "gemini-embedding-001"

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
        "from", "get", "has", "have", "how", "in", "is", "it", "its", "many",
        "much", "of", "on", "or", "our", "show", "that", "the", "their", "them",
        "there", "these", "this", "to", "what", "when", "where", "which", "who",
        "with", "per", "all", "can", "into", "about", "been", "being", "than",
    }
)


def _simple_stem(token: str) -> str:
    """Lightweight suffix stemmer so plurals and verb forms map closer together."""
    if len(token) <= 3:
        return token
    for suffix in ("ies", "ing", "ers", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            if suffix == "ies":
                return token[:-3] + "y"
            return token[: -len(suffix)]
    return token


_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("receiver", "beneficiary", "recipient", "payee"),
    ("sender", "remitter", "payer"),
    ("amount", "total", "sum", "value", "rupee", "usd"),
    ("revenue", "sales", "income"),
    ("employee", "staff", "crew", "worker"),
    ("supplier", "vendor", "provider"),
    ("refund", "reimbursement", "return"),
    ("price", "cost", "charge", "fee"),
    ("account", "ac", "acct"),
)
_SYNONYM_MAP: dict[str, str] = {
    _simple_stem(word): group[0]
    for group in _SYNONYM_GROUPS
    for word in group
}


class LocalSemanticEmbeddingFunction(EmbeddingFunction[Documents]):
    """Deterministic local dense embedding function using signed feature hashing.

    Combines stemmed unigrams, bigrams, and character 4-grams into an L2-normalized
    dense vector. Requires zero network downloads and runs in milliseconds, making
    it ideal for offline mode, CI tests, and instant retrieval benchmarks.
    """

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    @staticmethod
    def name() -> str:
        return "local_semantic_hash"

    def default_space(self) -> Space:
        return "cosine"

    def get_config(self) -> dict[str, Any]:
        return {"dim": self.dim}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> LocalSemanticEmbeddingFunction:
        return LocalSemanticEmbeddingFunction(dim=int(config.get("dim", 512)))

    def _embed_one(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        raw_tokens = _TOKEN_RE.findall(text.lower())
        tokens = [_simple_stem(t) for t in raw_tokens if t not in _STOPWORDS and len(t) > 1]

        def _add_feature(feat: str, weight: float) -> None:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest[:4], "little")
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[val % self.dim] += sign * weight

        # Word unigrams (highest weight) + canonical synonym concept
        for tok in tokens:
            _add_feature(f"w:{tok}", 2.0)
            canon = _SYNONYM_MAP.get(tok)
            if canon:
                _add_feature(f"syn:{canon}", 1.8)
            # Subword 4-grams for partial/morphological matching
            if len(tok) >= 4:
                padded = f"<{tok}>"
                for i in range(len(padded) - 3):
                    _add_feature(f"c:{padded[i:i+4]}", 0.35)

        # Word bigrams for phrase precision
        for i in range(len(tokens) - 1):
            _add_feature(f"b:{tokens[i]}_{tokens[i+1]}", 1.2)

        norm = float(math.sqrt(float(np.dot(vec, vec))))
        if norm > 0.0:
            vec /= norm
        else:
            vec[0] = 1.0
        return vec

    def __call__(self, input: Documents) -> Embeddings:
        return [self._embed_one(doc) for doc in input]

    def embed_query(self, input: Documents) -> Embeddings:
        return self.__call__(input)


class GeminiEmbeddingFunction(EmbeddingFunction[Documents]):
    """ChromaDB embedding function powered by Google GenAI embeddings."""

    def __init__(
        self,
        api_key: str | None = None,
        client: genai.Client | None = None,
        model: str = DEFAULT_GEMINI_EMBED_MODEL,
    ) -> None:
        if client is None and not (api_key and api_key.strip()):
            raise ValueError("GeminiEmbeddingFunction requires an api_key or client.")
        self._client = client or genai.Client(api_key=api_key.strip())
        self.model = model

    @staticmethod
    def name() -> str:
        return "gemini_embedding"

    def default_space(self) -> Space:
        return "cosine"

    def get_config(self) -> dict[str, Any]:
        return {"model": self.model}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> GeminiEmbeddingFunction:
        raise NotImplementedError(
            "Pass api_key or client explicitly when initializing GeminiEmbeddingFunction."
        )

    def _embed_batch(self, texts: list[str], task_type: str) -> Embeddings:
        if not texts:
            return []
        response = self._client.models.embed_content(
            model=self.model,
            contents=texts,
            config=types.EmbedContentConfig(task_type=task_type),
        )
        return [np.array(item.values, dtype=np.float32) for item in response.embeddings]

    def __call__(self, input: Documents) -> Embeddings:
        return self._embed_batch(list(input), task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, input: Documents) -> Embeddings:
        return self._embed_batch(list(input), task_type="RETRIEVAL_QUERY")


class BedrockTitanEmbeddingFunction(EmbeddingFunction[Documents]):
    """ChromaDB embedding function powered by AWS Bedrock Titan Text Embeddings v2."""

    def __init__(
        self,
        *,
        bedrock_client: BedrockClient | None = None,
        region_name: str | None = None,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
        model: str = DEFAULT_BEDROCK_EMBED_MODEL,
    ) -> None:
        self._client = bedrock_client or BedrockClient(
            region_name=region_name,
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
            aws_session_token=aws_session_token,
        )
        self.model = model

    @staticmethod
    def name() -> str:
        return "bedrock_titan"

    def default_space(self) -> Space:
        return "cosine"

    def get_config(self) -> dict[str, Any]:
        return {"model": self.model}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> BedrockTitanEmbeddingFunction:
        raise NotImplementedError(
            "Initialize BedrockTitanEmbeddingFunction with AWS credentials or a BedrockClient."
        )

    def __call__(self, input: Documents) -> Embeddings:
        return [
            np.array(self._client.embed_text(text, model=self.model), dtype=np.float32)
            for text in input
        ]

    def embed_query(self, input: Documents) -> Embeddings:
        return self.__call__(input)


def get_embedding_function(
    mode: str = "local",
    *,
    api_key: str | None = None,
    client: genai.Client | None = None,
    bedrock_client: BedrockClient | None = None,
) -> EmbeddingFunction[Documents]:
    """Return an embedding function based on mode ('local', 'gemini', 'bedrock', or 'auto')."""
    normalized = mode.lower().strip()
    if normalized == "bedrock":
        return BedrockTitanEmbeddingFunction(bedrock_client=bedrock_client)
    if normalized == "gemini":
        return GeminiEmbeddingFunction(api_key=api_key, client=client)
    if normalized == "auto":
        if bedrock_client is not None:
            return BedrockTitanEmbeddingFunction(bedrock_client=bedrock_client)
        if client is not None or (api_key and api_key.strip()):
            return GeminiEmbeddingFunction(api_key=api_key, client=client)
    return LocalSemanticEmbeddingFunction()
