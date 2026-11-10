from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest
from resolveai_api.db.session import TenantDatabase
from resolveai_api.domain.enums import IncidentSeverity, IncidentStatus, IncidentType
from resolveai_api.llm.prompts import PromptRepository
from resolveai_api.llm.provider import ScriptedModelProvider
from resolveai_api.llm.schemas import PlannerDecision
from resolveai_api.orchestration.schemas import (
    Evidence,
    WorkflowFinalStatus,
    WorkflowIncident,
    WorkflowState,
)
from resolveai_api.orchestration.service import ResolutionWorkflow
from resolveai_api.tools.client import SimulatorClient


def scripted_state() -> WorkflowState:
    payment_id = uuid4()
    return {
        "incident": WorkflowIncident(
            id=uuid4(),
            incident_type=IncidentType.PAYMENT_CAPTURED_ORDER_MISSING,
            status=IncidentStatus.INVESTIGATING,
            severity=IncidentSeverity.HIGH,
            title="Payment captured, order missing",
            description="Synthetic deterministic incident",
            correlation_key="deterministic-graph-test",
            version=1,
            payment_id=payment_id,
        ),
        "investigation_tasks": [],
        "evidence": [
            Evidence(
                id="payment.state",
                node="payment_investigator",
                source="query_payment",
                facts={
                    "id": str(payment_id),
                    "status": "captured",
                    "customer_ref": "customer-test",
                    "amount": "25.00",
                    "currency": "USD",
                },
            ),
            Evidence(
                id="order.by_payment",
                node="order_investigator",
                source="find_order_by_payment",
                facts={"orders": []},
            ),
        ],
        "findings": [],
        "candidate_root_causes": [],
        "resolution_plan": None,
        "risk_decisions": [],
        "tool_executions": [],
        "verification_results": [],
        "final_status": WorkflowFinalStatus.RUNNING,
        "completed_nodes": [],
    }


@pytest.mark.asyncio
async def test_scripted_model_is_deterministic_and_schema_validated() -> None:
    state = scripted_state()
    provider = ScriptedModelProvider()
    prompt = PromptRepository().load("planner.v1")
    input_data = {
        "incident": state["incident"].model_dump(mode="json"),
        "evidence": [item.model_dump(mode="json") for item in state["evidence"]],
        "findings": [],
    }

    first_call = await provider.generate(
        prompt=prompt, input_data=input_data, output_model=PlannerDecision
    )
    second_call = await provider.generate(
        prompt=prompt, input_data=input_data, output_model=PlannerDecision
    )
    first = ResolutionWorkflow._compile_plan(state, first_call.output)
    second = ResolutionWorkflow._compile_plan(state, second_call.output)

    assert first == second
    assert [action.tool for action in first.actions] == ["create_order", "send_notification"]
    assert first.actions[0].input.total_amount == Decimal("25.00")
    assert first.root_causes[0].code == "CAPTURE_COMMITTED_ORDER_CREATE_MISSING"
    assert first_call.usage.prompt_version == "planner.v1"


def test_graph_has_parallel_investigator_fanout_and_join() -> None:
    workflow = ResolutionWorkflow(
        cast(TenantDatabase, object()),
        cast(SimulatorClient, object()),
    )
    graph = workflow.graph.get_graph()
    edges = {(edge.source, edge.target) for edge in graph.edges}

    investigators = {
        "payment_investigator",
        "order_investigator",
        "inventory_investigator",
    }
    assert {("supervisor", node) for node in investigators} <= edges
    assert {(node, "planner") for node in investigators} <= edges
    assert {
        "supervisor",
        *investigators,
        "planner",
        "policy_risk_check",
        "executor",
        "verifier",
    } <= set(graph.nodes)
