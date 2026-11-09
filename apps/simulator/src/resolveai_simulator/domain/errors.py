class SimulatorDomainError(Exception):
    status_code = 400
    code = "domain_error"


class RecordNotFound(SimulatorDomainError):
    status_code = 404
    code = "not_found"


class DomainConflict(SimulatorDomainError):
    status_code = 409
    code = "conflict"


class InvalidTransition(DomainConflict):
    code = "invalid_transition"


class IdempotencyConflict(DomainConflict):
    code = "idempotency_conflict"
