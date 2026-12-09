"""AWS Bedrock Runtime client for Anthropic Claude (Converse API) & Titan Embeddings via boto3."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

DEFAULT_BEDROCK_REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1"

DEFAULT_BEDROCK_MODEL = "us.anthropic.claude-3-5-haiku-20241022-v1:0"

BEDROCK_CLAUDE_MODELS: tuple[str, ...] = (
    "us.anthropic.claude-3-5-haiku-20241022-v1:0",
    "us.anthropic.claude-3-7-sonnet-20250219-v1:0",
    "us.anthropic.claude-sonnet-4-20250514-v1:0",
    "anthropic.claude-3-5-sonnet-20241022-v2:0",
)

BEDROCK_REGIONS: tuple[str, ...] = (
    "us-east-1",
    "us-west-2",
    "eu-west-1",
    "eu-central-1",
    "ap-south-1",
    "ap-southeast-1",
)

DEFAULT_BEDROCK_EMBED_MODEL = "amazon.titan-embed-text-v2:0"

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(.*?)```", re.IGNORECASE | re.DOTALL)


def has_aws_credentials(
    *,
    aws_access_key_id: str | None = None,
    aws_secret_access_key: str | None = None,
) -> bool:
    """Return True if explicit AWS keys or default boto3 credentials are available."""
    if (aws_access_key_id and aws_access_key_id.strip()) and (
        aws_secret_access_key and aws_secret_access_key.strip()
    ):
        return True
    try:
        creds = boto3.Session().get_credentials()
        return creds is not None and bool(creds.access_key)
    except Exception:
        return False


class BedrockClient:
    """Thin wrapper around boto3's `bedrock-runtime` client using the Converse API."""

    provider: str = "bedrock"

    def __init__(
        self,
        *,
        region_name: str | None = None,
        aws_access_key_id: str | None = None,
        aws_secret_access_key: str | None = None,
        aws_session_token: str | None = None,
        runtime_client: Any | None = None,
    ) -> None:
        self.region_name = (region_name or DEFAULT_BEDROCK_REGION).strip() or "us-east-1"

        if runtime_client is not None:
            self._runtime = runtime_client
            return

        client_kwargs: dict[str, Any] = {"region_name": self.region_name}
        if aws_access_key_id and aws_access_key_id.strip():
            client_kwargs["aws_access_key_id"] = aws_access_key_id.strip()
        if aws_secret_access_key and aws_secret_access_key.strip():
            client_kwargs["aws_secret_access_key"] = aws_secret_access_key.strip()
        if aws_session_token and aws_session_token.strip():
            client_kwargs["aws_session_token"] = aws_session_token.strip()

        self._runtime = boto3.client("bedrock-runtime", **client_kwargs)

    def generate(
        self,
        prompt: str,
        *,
        model: str = DEFAULT_BEDROCK_MODEL,
        system_instruction: str | None = None,
        temperature: float = 0.1,
        max_output_tokens: int = 1024,
        json_mode: bool = False,
    ) -> str:
        """Invoke a Claude model on AWS Bedrock via the Converse API."""
        request: dict[str, Any] = {
            "modelId": model,
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {
                "temperature": float(temperature),
                "maxTokens": int(max_output_tokens),
            },
        }
        if system_instruction:
            request["system"] = [{"text": system_instruction}]

        try:
            response = self._runtime.converse(**request)
        except NoCredentialsError as err:
            raise RuntimeError(
                "AWS credentials not found. Set AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY "
                "or configure ~/.aws/credentials."
            ) from err
        except ClientError as err:
            error_info = err.response.get("Error", {})
            code = error_info.get("Code", "ClientError")
            msg = error_info.get("Message", str(err))
            raise RuntimeError(f"AWS Bedrock error ({code}): {msg}") from err
        except BotoCoreError as err:
            raise RuntimeError(f"AWS Bedrock connection error: {err}") from err

        blocks = response.get("output", {}).get("message", {}).get("content", [])
        text_parts = [block["text"] for block in blocks if isinstance(block, dict) and "text" in block]
        text = "\n".join(text_parts).strip()
        if not text:
            raise RuntimeError(
                "AWS Bedrock returned an empty response. Try rephrasing your question."
            )

        if json_mode:
            fence = _JSON_FENCE_RE.search(text)
            if fence:
                text = fence.group(1).strip()

        return text

    def embed_text(
        self,
        text: str,
        *,
        model: str = DEFAULT_BEDROCK_EMBED_MODEL,
    ) -> list[float]:
        """Generate a normalized dense embedding vector via AWS Bedrock Titan Embeddings."""
        body = json.dumps({"inputText": text, "normalize": True})
        try:
            response = self._runtime.invoke_model(
                modelId=model,
                body=body,
                contentType="application/json",
                accept="application/json",
            )
        except NoCredentialsError as err:
            raise RuntimeError("AWS credentials not found for Bedrock embeddings.") from err
        except ClientError as err:
            error_info = err.response.get("Error", {})
            code = error_info.get("Code", "ClientError")
            msg = error_info.get("Message", str(err))
            raise RuntimeError(f"AWS Bedrock embedding error ({code}): {msg}") from err

        raw_body = response["body"].read()
        payload = json.loads(raw_body.decode("utf-8") if isinstance(raw_body, bytes) else raw_body)
        embedding = payload.get("embedding")
        if not embedding:
            raise RuntimeError("AWS Bedrock Titan returned an empty embedding.")
        return [float(x) for x in embedding]


def create_bedrock_client(
    *,
    region_name: str | None = None,
    aws_access_key_id: str | None = None,
    aws_secret_access_key: str | None = None,
    aws_session_token: str | None = None,
) -> BedrockClient:
    """Create a configured AWS Bedrock Runtime client."""
    return BedrockClient(
        region_name=region_name,
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        aws_session_token=aws_session_token,
    )
