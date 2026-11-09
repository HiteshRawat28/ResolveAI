from dataclasses import dataclass
from types import MappingProxyType

from pydantic import BaseModel

from resolveai_api.domain.enums import AgentRole

from .schemas import (
    CreateOrderInput,
    FindOrderByPaymentInput,
    IncidentEventsToolOutput,
    InventoryToolOutput,
    NotificationToolOutput,
    OrdersToolOutput,
    OrderToolOutput,
    PaymentToolOutput,
    QueryInventoryInput,
    QueryNotificationInput,
    QueryPaymentInput,
    RefundPaymentInput,
    ReleaseInventoryInput,
    ReserveInventoryInput,
    RetrieveIncidentEventsInput,
    SendNotificationInput,
)


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    mutation: bool
    allowed_roles: frozenset[AgentRole]


READ_ROLES = frozenset(AgentRole)
WRITE_ROLES = frozenset({AgentRole.EXECUTOR})

TOOL_DEFINITIONS = MappingProxyType(
    {
        item.name: item
        for item in (
            ToolDefinition(
                "query_payment", QueryPaymentInput, PaymentToolOutput, False, READ_ROLES
            ),
            ToolDefinition(
                "find_order_by_payment",
                FindOrderByPaymentInput,
                OrdersToolOutput,
                False,
                READ_ROLES,
            ),
            ToolDefinition(
                "query_inventory", QueryInventoryInput, InventoryToolOutput, False, READ_ROLES
            ),
            ToolDefinition(
                "query_notification",
                QueryNotificationInput,
                NotificationToolOutput,
                False,
                READ_ROLES,
            ),
            ToolDefinition(
                "retrieve_incident_events",
                RetrieveIncidentEventsInput,
                IncidentEventsToolOutput,
                False,
                READ_ROLES,
            ),
            ToolDefinition("create_order", CreateOrderInput, OrderToolOutput, True, WRITE_ROLES),
            ToolDefinition(
                "reserve_inventory",
                ReserveInventoryInput,
                InventoryToolOutput,
                True,
                WRITE_ROLES,
            ),
            ToolDefinition(
                "release_inventory",
                ReleaseInventoryInput,
                InventoryToolOutput,
                True,
                WRITE_ROLES,
            ),
            ToolDefinition(
                "refund_payment", RefundPaymentInput, PaymentToolOutput, True, WRITE_ROLES
            ),
            ToolDefinition(
                "send_notification",
                SendNotificationInput,
                NotificationToolOutput,
                True,
                WRITE_ROLES,
            ),
        )
    }
)


def tools_for_role(role: AgentRole) -> tuple[ToolDefinition, ...]:
    return tuple(
        definition for definition in TOOL_DEFINITIONS.values() if role in definition.allowed_roles
    )
