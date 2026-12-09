"""Tests for the SQL vs Document query router."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.router import route_question, route_question_heuristic


class TestHeuristicRouter:
    @pytest.mark.parametrize(
        "question",
        [
            "How many customers are in each loyalty tier?",
            "What is the total revenue from completed orders by store region?",
            "List suppliers with reliability score below 4.2",
            "What is the average hourly wage for each employee role?",
        ],
    )
    def test_routes_analytics_questions_to_sql(self, question):
        decision = route_question_heuristic(
            question,
            table_names=["customers", "orders", "stores", "suppliers", "employees"],
            document_names=["company_handbook.pdf"],
        )
        assert decision.route == "sql"
        assert decision.method == "heuristic"

    @pytest.mark.parametrize(
        "question",
        [
            "What is the refund eligibility window and manager approval policy?",
            "When do loyalty reward points expire?",
            "What is the tuition reimbursement cap and PTO accrual rule?",
            "What is the mandatory data breach notification window?",
        ],
    )
    def test_routes_policy_questions_to_document(self, question):
        decision = route_question_heuristic(
            question,
            table_names=["customers", "orders", "employees"],
            document_names=["company_handbook.pdf"],
        )
        assert decision.route == "document"
        assert decision.method == "heuristic"


class TestRouteQuestion:
    def test_forces_sql_when_no_documents(self):
        decision = route_question(
            "What is the refund policy?", has_database=True, has_documents=False
        )
        assert decision.route == "sql"
        assert decision.method == "forced"

    def test_forces_document_when_no_database(self):
        decision = route_question(
            "Count all orders", has_database=False, has_documents=True
        )
        assert decision.route == "document"
        assert decision.method == "forced"

    def test_raises_when_neither_source_loaded(self):
        with pytest.raises(ValueError):
            route_question("Hello", has_database=False, has_documents=False)

    def test_llm_router_parses_json_response(self):
        client = MagicMock()
        client.models.generate_content.return_value = SimpleNamespace(
            text='{"route": "document", "confidence": 0.94, "reason": "Asks about refund policy."}'
        )
        decision = route_question(
            "What is our refund policy?",
            has_database=True,
            has_documents=True,
            table_names=["orders"],
            document_names=["company_handbook.pdf"],
            client=client,
            use_llm=True,
        )
        assert decision.route == "document"
        assert decision.confidence == 0.94
        assert decision.method == "llm"

    def test_llm_router_falls_back_to_heuristic_on_error(self):
        client = MagicMock()
        client.models.generate_content.side_effect = RuntimeError("API error")
        decision = route_question(
            "How many completed orders were placed?",
            has_database=True,
            has_documents=True,
            table_names=["orders"],
            document_names=["company_handbook.pdf"],
            client=client,
            use_llm=True,
        )
        assert decision.route == "sql"
        assert decision.method == "heuristic"

    def test_hybrid_route_heuristic(self):
        decision = route_question(
            "Which suppliers fall below the minimum reliability score in the handbook?",
            has_database=True,
            has_documents=True,
            table_names=["suppliers", "orders"],
            document_names=["company_handbook.pdf"],
            use_llm=False,
            allow_hybrid=True,
        )
        assert decision.route == "hybrid"

    def test_llm_router_supports_hybrid_when_enabled(self):
        client = MagicMock()
        client.models.generate_content.return_value = SimpleNamespace(
            text='{"route": "hybrid", "confidence": 0.91, "reason": "Needs handbook SLA and order records."}'
        )
        decision = route_question(
            "Which stores violate the drive-thru SLA in the handbook?",
            has_database=True,
            has_documents=True,
            table_names=["stores", "orders"],
            document_names=["company_handbook.pdf"],
            client=client,
            use_llm=True,
            allow_hybrid=True,
        )
        assert decision.route == "hybrid"
        assert decision.method == "llm"
