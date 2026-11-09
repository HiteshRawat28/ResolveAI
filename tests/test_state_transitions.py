import pytest
from resolveai_api.domain.enums import IncidentStatus, PaymentStatus
from resolveai_api.domain.transitions import (
    INCIDENT_TRANSITIONS,
    PAYMENT_TRANSITIONS,
    InvalidStateTransition,
    require_transition,
)


def test_documented_incident_path_is_allowed() -> None:
    path = (
        IncidentStatus.DETECTED,
        IncidentStatus.INVESTIGATING,
        IncidentStatus.PLANNED,
        IncidentStatus.APPROVED,
        IncidentStatus.EXECUTING,
        IncidentStatus.VERIFYING,
        IncidentStatus.RESOLVED,
    )

    for current, target in zip(path[:-1], path[1:], strict=True):
        require_transition(current, target, INCIDENT_TRANSITIONS)


def test_terminal_payment_cannot_transition() -> None:
    with pytest.raises(InvalidStateTransition, match="refunded -> captured"):
        require_transition(
            PaymentStatus.REFUNDED,
            PaymentStatus.CAPTURED,
            PAYMENT_TRANSITIONS,
        )
