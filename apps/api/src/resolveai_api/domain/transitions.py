from collections.abc import Mapping
from enum import StrEnum

from .enums import (
    AgentRunStatus,
    ApprovalStatus,
    CustomerStatus,
    IncidentStatus,
    InvariantViolationStatus,
    OrderStatus,
    PaymentStatus,
    ResolutionPlanStatus,
    TenantStatus,
    ToolExecutionStatus,
    UserStatus,
)


class InvalidStateTransition(ValueError):
    """Raised when deterministic domain state rules reject a transition."""


TENANT_TRANSITIONS = {
    TenantStatus.ACTIVE: {TenantStatus.SUSPENDED, TenantStatus.DISABLED},
    TenantStatus.SUSPENDED: {TenantStatus.ACTIVE, TenantStatus.DISABLED},
    TenantStatus.DISABLED: set(),
}

USER_TRANSITIONS = {
    UserStatus.INVITED: {UserStatus.ACTIVE, UserStatus.DISABLED},
    UserStatus.ACTIVE: {UserStatus.SUSPENDED, UserStatus.DISABLED},
    UserStatus.SUSPENDED: {UserStatus.ACTIVE, UserStatus.DISABLED},
    UserStatus.DISABLED: set(),
}

CUSTOMER_TRANSITIONS = {
    CustomerStatus.ACTIVE: {CustomerStatus.BLOCKED, CustomerStatus.ARCHIVED},
    CustomerStatus.BLOCKED: {CustomerStatus.ACTIVE, CustomerStatus.ARCHIVED},
    CustomerStatus.ARCHIVED: set(),
}

PAYMENT_TRANSITIONS = {
    PaymentStatus.PENDING: {
        PaymentStatus.AUTHORIZED,
        PaymentStatus.CAPTURED,
        PaymentStatus.FAILED,
        PaymentStatus.OUTCOME_UNKNOWN,
    },
    PaymentStatus.AUTHORIZED: {
        PaymentStatus.CAPTURED,
        PaymentStatus.FAILED,
        PaymentStatus.OUTCOME_UNKNOWN,
    },
    PaymentStatus.CAPTURED: {PaymentStatus.REFUNDED},
    PaymentStatus.OUTCOME_UNKNOWN: {
        PaymentStatus.AUTHORIZED,
        PaymentStatus.CAPTURED,
        PaymentStatus.FAILED,
    },
    PaymentStatus.REFUNDED: set(),
    PaymentStatus.FAILED: set(),
}

ORDER_TRANSITIONS = {
    OrderStatus.PENDING: {
        OrderStatus.PAYMENT_PENDING,
        OrderStatus.CONFIRMED,
        OrderStatus.CANCELLED,
        OrderStatus.NEEDS_REVIEW,
    },
    OrderStatus.PAYMENT_PENDING: {
        OrderStatus.CONFIRMED,
        OrderStatus.CANCELLED,
        OrderStatus.NEEDS_REVIEW,
    },
    OrderStatus.CONFIRMED: {
        OrderStatus.FULFILLING,
        OrderStatus.CANCELLED,
        OrderStatus.NEEDS_REVIEW,
    },
    OrderStatus.FULFILLING: {
        OrderStatus.COMPLETED,
        OrderStatus.NEEDS_REVIEW,
    },
    OrderStatus.NEEDS_REVIEW: {
        OrderStatus.PAYMENT_PENDING,
        OrderStatus.CONFIRMED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.COMPLETED: set(),
    OrderStatus.CANCELLED: set(),
}

INCIDENT_TRANSITIONS = {
    IncidentStatus.DETECTED: {IncidentStatus.INVESTIGATING, IncidentStatus.FAILED},
    IncidentStatus.INVESTIGATING: {
        IncidentStatus.PLANNED,
        IncidentStatus.FAILED,
        IncidentStatus.NEEDS_REVIEW,
    },
    IncidentStatus.PLANNED: {
        IncidentStatus.AWAITING_APPROVAL,
        IncidentStatus.APPROVED,
        IncidentStatus.FAILED,
    },
    IncidentStatus.AWAITING_APPROVAL: {
        IncidentStatus.APPROVED,
        IncidentStatus.FAILED,
        IncidentStatus.NEEDS_REVIEW,
    },
    IncidentStatus.APPROVED: {
        IncidentStatus.EXECUTING,
        IncidentStatus.NEEDS_REVIEW,
    },
    IncidentStatus.EXECUTING: {
        IncidentStatus.VERIFYING,
        IncidentStatus.FAILED,
        IncidentStatus.NEEDS_REVIEW,
    },
    IncidentStatus.VERIFYING: {
        IncidentStatus.RESOLVED,
        IncidentStatus.FAILED,
        IncidentStatus.NEEDS_REVIEW,
    },
    IncidentStatus.NEEDS_REVIEW: {
        IncidentStatus.INVESTIGATING,
        IncidentStatus.PLANNED,
        IncidentStatus.FAILED,
    },
    IncidentStatus.RESOLVED: set(),
    IncidentStatus.FAILED: set(),
}

PLAN_TRANSITIONS = {
    ResolutionPlanStatus.DRAFT: {
        ResolutionPlanStatus.PROPOSED,
        ResolutionPlanStatus.SUPERSEDED,
    },
    ResolutionPlanStatus.PROPOSED: {
        ResolutionPlanStatus.AWAITING_APPROVAL,
        ResolutionPlanStatus.APPROVED,
        ResolutionPlanStatus.REJECTED,
        ResolutionPlanStatus.SUPERSEDED,
    },
    ResolutionPlanStatus.AWAITING_APPROVAL: {
        ResolutionPlanStatus.APPROVED,
        ResolutionPlanStatus.REJECTED,
        ResolutionPlanStatus.SUPERSEDED,
    },
    ResolutionPlanStatus.APPROVED: {
        ResolutionPlanStatus.EXECUTING,
        ResolutionPlanStatus.SUPERSEDED,
    },
    ResolutionPlanStatus.EXECUTING: {
        ResolutionPlanStatus.COMPLETED,
        ResolutionPlanStatus.FAILED,
    },
    ResolutionPlanStatus.REJECTED: {ResolutionPlanStatus.SUPERSEDED},
    ResolutionPlanStatus.COMPLETED: set(),
    ResolutionPlanStatus.FAILED: set(),
    ResolutionPlanStatus.SUPERSEDED: set(),
}

APPROVAL_TRANSITIONS = {
    ApprovalStatus.PENDING: {
        ApprovalStatus.APPROVED,
        ApprovalStatus.REJECTED,
        ApprovalStatus.REQUEST_CHANGES,
        ApprovalStatus.EXPIRED,
        ApprovalStatus.CANCELLED,
    },
    ApprovalStatus.APPROVED: set(),
    ApprovalStatus.REJECTED: set(),
    ApprovalStatus.REQUEST_CHANGES: set(),
    ApprovalStatus.EXPIRED: set(),
    ApprovalStatus.CANCELLED: set(),
}

TOOL_EXECUTION_TRANSITIONS = {
    ToolExecutionStatus.PENDING: {
        ToolExecutionStatus.RUNNING,
        ToolExecutionStatus.FAILED,
    },
    ToolExecutionStatus.RUNNING: {
        ToolExecutionStatus.SUCCEEDED,
        ToolExecutionStatus.FAILED,
        ToolExecutionStatus.OUTCOME_UNKNOWN,
    },
    ToolExecutionStatus.OUTCOME_UNKNOWN: {ToolExecutionStatus.RECONCILED},
    ToolExecutionStatus.SUCCEEDED: set(),
    ToolExecutionStatus.FAILED: set(),
    ToolExecutionStatus.RECONCILED: set(),
}

VIOLATION_TRANSITIONS = {
    InvariantViolationStatus.OPEN: {
        InvariantViolationStatus.RESOLVED,
        InvariantViolationStatus.WAIVED,
    },
    InvariantViolationStatus.RESOLVED: set(),
    InvariantViolationStatus.WAIVED: set(),
}

AGENT_RUN_TRANSITIONS = {
    AgentRunStatus.QUEUED: {AgentRunStatus.RUNNING, AgentRunStatus.CANCELLED},
    AgentRunStatus.RUNNING: {
        AgentRunStatus.SUCCEEDED,
        AgentRunStatus.FAILED,
        AgentRunStatus.CANCELLED,
    },
    AgentRunStatus.SUCCEEDED: set(),
    AgentRunStatus.FAILED: set(),
    AgentRunStatus.CANCELLED: set(),
}


def require_transition[StatusT: StrEnum](
    current: StatusT,
    target: StatusT,
    allowed: Mapping[StatusT, set[StatusT]],
) -> None:
    if target not in allowed[current]:
        raise InvalidStateTransition(f"cannot transition {current.value} -> {target.value}")
