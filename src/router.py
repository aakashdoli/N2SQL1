"""Query router deciding whether a question needs SQL execution or Document RAG."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from google import genai
from google.genai import types

from src.llm import DEFAULT_MODEL, _extract_response_text, create_client

RouteType = Literal["sql", "document", "hybrid"]

_DOC_PATTERNS = re.compile(
    r"\b("
    r"policy|policies|rule|rules|guideline|guidelines|handbook|manual|procedure|"
    r"sla|compliance|standard|standards|pledge|mission|goal|goals|target|targets|"
    r"eligible|eligibility|qualify|qualifies|requirement|requirements|mandatory|"
    r"expire|expiration|window|notice|advance|reimbursement|tuition|pto|"
    r"paid time off|benefit|benefits|insurance|discount|allergen|allergens|"
    r"sanitiz\w*|holding time|temperature|cooler|fryer|sodium|servsafe|"
    r"certification|audit|audits|privacy|pii|breach|pci|retention|escalation|"
    r"voucher|non-refundable|refund\s+(?:window|policy|processing|approval)|"
    r"earn rate|multiplier|redemption|corrective action|safety stock|buffer|"
    r"predictability bonus|compostable|thresholds?|perks?"
    r")\b",
    re.IGNORECASE,
)

_SQL_PATTERNS = re.compile(
    r"\b("
    r"how many|count|total|sum|average|avg|mean|max|maximum|min|minimum|"
    r"top\s+\d+|bottom\s+\d+|highest|lowest|most|least|rank|ranking|"
    r"breakdown|distribution|by\s+(?:city|region|category|tier|channel|role|priority|store|gender)|"
    r"per\s+(?:store|city|region|category|customer|employee|order|campaign)|"
    r"list\s+(?:all|the)|show\s+(?:me|all|the)|which\s+(?:store|customer|supplier|item|campaign|employee|city)|"
    r"revenue|profit|margin|spent|spend|conversions|roi|wage|wages|salary|"
    r"stock_kg|reorder_level|below reorder|in\s+2025|q[1-4]\s+2025|"
    r"ordered|purchased|tickets|open tickets|refunded orders|completed orders"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouteDecision:
    """Routing decision for a user question."""

    route: RouteType
    confidence: float
    reason: str
    method: Literal["llm", "heuristic", "forced"]


def route_question_heuristic(
    question: str,
    *,
    table_names: list[str] | None = None,
    document_names: list[str] | None = None,
    allow_hybrid: bool = False,
) -> RouteDecision:
    """Fast deterministic router using domain & analytical signal scoring."""
    q_lower = question.lower()
    doc_hits = _DOC_PATTERNS.findall(question)
    sql_hits = _SQL_PATTERNS.findall(question)

    doc_score = len(doc_hits) * 2.0
    sql_score = len(sql_hits) * 1.8

    # Boost SQL score if the question explicitly references DB table names
    for table in table_names or []:
        t_clean = table.lower().replace("_", " ")
        if table.lower() in q_lower or t_clean in q_lower:
            sql_score += 1.2

    # Boost Document score if the question mentions a PDF filename or "document"/"pdf"
    if re.search(r"\b(pdf|document|handbook|page|section)\b", q_lower):
        doc_score += 2.5
    for doc_name in document_names or []:
        stem = doc_name.rsplit(".", 1)[0].lower().replace("_", " ")
        if doc_name.lower() in q_lower or (len(stem) > 3 and stem in q_lower):
            doc_score += 2.5

    # Policy questions often ask "what is the ... policy / rule / limit / threshold"
    if re.search(r"\b(what is the|what are the|when do|how long|who must)\b", q_lower) and doc_score > 0:
        doc_score += 1.0

    # Detect hybrid questions combining both structured DB metrics AND policy/handbook rules
    if (
        allow_hybrid
        and doc_score >= 2.0
        and sql_score >= 2.5
        and re.search(
            r"\b(violat\w*|meet\w*|exceed\w*|below|above|comply|compliance|against|compared to|handbook|policy|sla|target)\b",
            q_lower,
        )
        and re.search(
            r"\b(which|how many|list|show|stores|suppliers|orders|tickets|employees|customers)\b",
            q_lower,
        )
    ):
        return RouteDecision(
            route="hybrid",
            confidence=0.85,
            reason="Requires checking database records against policy/SLA rules in PDFs.",
            method="heuristic",
        )

    total = doc_score + sql_score
    if doc_score > sql_score:
        conf = round(min(0.95, 0.55 + (doc_score - sql_score) / max(total, 1.0) * 0.4), 2)
        terms = ", ".join(sorted({h.lower() for h in doc_hits})[:3]) or "document context"
        return RouteDecision(
            route="document",
            confidence=conf,
            reason=f"Matched policy/document indicators ({terms}).",
            method="heuristic",
        )

    conf = round(min(0.95, 0.55 + (sql_score - doc_score) / max(total, 1.0) * 0.4), 2)
    terms = ", ".join(sorted({h.lower() for h in sql_hits})[:3]) or "structured data query"
    return RouteDecision(
        route="sql",
        confidence=conf,
        reason=f"Matched structured data/analytics indicators ({terms}).",
        method="heuristic",
    )


def route_question(
    question: str,
    *,
    has_database: bool = True,
    has_documents: bool = True,
    table_names: list[str] | None = None,
    document_names: list[str] | None = None,
    api_key: str | None = None,
    client: genai.Client | None = None,
    model: str = DEFAULT_MODEL,
    use_llm: bool = True,
    allow_hybrid: bool = False,
) -> RouteDecision:
    """Route a user question to 'sql', 'document', or optionally 'hybrid'.

    Automatically falls back to available sources when only one modality is loaded,
    or to the heuristic router if no LLM client is supplied.
    """
    if has_database and not has_documents:
        return RouteDecision(
            route="sql",
            confidence=1.0,
            reason="No PDF documents indexed; routing to SQL database.",
            method="forced",
        )
    if has_documents and not has_database:
        return RouteDecision(
            route="document",
            confidence=1.0,
            reason="No SQL database loaded; routing to Document RAG.",
            method="forced",
        )
    if not has_database and not has_documents:
        raise ValueError("Neither a database nor PDF documents are loaded.")

    if not use_llm or (client is None and not (api_key and api_key.strip())):
        return route_question_heuristic(
            question,
            table_names=table_names,
            document_names=document_names,
            allow_hybrid=allow_hybrid,
        )

    try:
        genai_client = client or create_client(api_key or "")
        tables_str = ", ".join(table_names or ["(unknown)"])
        docs_str = ", ".join(document_names or ["(unknown)"])

        valid_routes = ("sql", "document", "hybrid") if allow_hybrid else ("sql", "document")
        hybrid_clause = (
            "- Choose 'hybrid' ONLY when answering requires BOTH a rule/threshold/target from "
            "the PDF documents AND live records/metrics from the SQL database.\n"
            if allow_hybrid
            else ""
        )
        route_choices = "'sql', 'document', or 'hybrid'" if allow_hybrid else "'sql' or 'document'"

        prompt = (
            f"Available SQL database tables: {tables_str}\n"
            f"Available PDF documents: {docs_str}\n\n"
            f"User question: {question}\n\n"
            f"Classify whether this question should be answered using {route_choices}.\n"
            "- Choose 'sql' for counts, aggregations, rankings, specific records, financial metrics, "
            "store/order/customer/employee/inventory/ticket data.\n"
            "- Choose 'document' for company policies, rules, SLAs, guidelines, benefits, "
            "compliance requirements, strategic targets, or explanations from the PDFs.\n"
            f"{hybrid_clause}\n"
            f'Respond ONLY with valid JSON: {{"route": {route_choices}, "confidence": 0.0-1.0, "reason": "short 1-sentence reason"}}'
        )

        response = genai_client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=150,
                response_mime_type="application/json",
            ),
        )
        raw = _extract_response_text(response)
        parsed = json.loads(raw)
        route = str(parsed.get("route", "")).lower().strip()
        if route not in valid_routes:
            raise ValueError(f"Unexpected route '{route}'")
        confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.85))))
        reason = str(parsed.get("reason", "Classified by Gemini router.")).strip()
        return RouteDecision(
            route=route,  # type: ignore[arg-type]
            confidence=round(confidence, 2),
            reason=reason,
            method="llm",
        )
    except Exception:
        return route_question_heuristic(
            question,
            table_names=table_names,
            document_names=document_names,
            allow_hybrid=allow_hybrid,
        )
