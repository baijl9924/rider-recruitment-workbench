"""Strict Candidate State Machine for Shared Interface Contract v1.

Covers all 8 contract states:
  new | collecting | complete | booked | interviewed | hired | rejected | handoff
Every illegal state transition is explicitly rejected with 409 INVALID_STATE_TRANSITION.
"""

from __future__ import annotations

from app.core.errors import AppError

ALL_CANDIDATE_STATES: tuple[str, ...] = (
    "new",
    "collecting",
    "complete",
    "booked",
    "interviewed",
    "hired",
    "rejected",
    "handoff",
)

# Explicit directed transition graph across all 8 states (21 legal, 43 illegal out of 64 pairs)
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"collecting", "handoff", "rejected"}),
    "collecting": frozenset({"complete", "handoff", "rejected"}),
    "complete": frozenset({"booked", "handoff", "rejected"}),
    "booked": frozenset({"interviewed", "complete", "handoff", "rejected"}),
    "interviewed": frozenset({"hired", "rejected", "handoff"}),
    "handoff": frozenset({"collecting", "complete", "booked", "interviewed", "rejected"}),
    "hired": frozenset(),      # Terminal state
    "rejected": frozenset(),   # Terminal state
}


def is_transition_allowed(current_status: str, target_status: str) -> bool:
    """Return True if transitioning from current_status to target_status is allowed."""
    if current_status not in ALLOWED_TRANSITIONS or target_status not in ALLOWED_TRANSITIONS:
        return False
    return target_status in ALLOWED_TRANSITIONS[current_status]


def validate_transition(
    current_status: str,
    target_status: str,
    *,
    reason: str | None = None,
    human_confirmed: bool = False,
) -> None:
    """Validate transition legality and human-confirmation / mandatory-reason guards."""
    if current_status not in ALLOWED_TRANSITIONS:
        raise AppError(422, "INVALID_STATUS", f"Unknown current status: '{current_status}'.")
    if target_status not in ALLOWED_TRANSITIONS:
        raise AppError(422, "INVALID_STATUS", f"Unknown target status: '{target_status}'.")

    if target_status not in ALLOWED_TRANSITIONS[current_status]:
        allowed = sorted(ALLOWED_TRANSITIONS[current_status])
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Illegal candidate state transition: '{current_status}' -> '{target_status}'. "
            f"Allowed targets from '{current_status}': {allowed}.",
        )

    if target_status == "rejected":
        if not reason or not reason.strip():
            raise AppError(
                422,
                "REASON_REQUIRED",
                "Marking a candidate as rejected ('标记不合适') requires a non-empty reason.",
            )

    if target_status == "hired" and not human_confirmed:
        raise AppError(
            422,
            "HUMAN_CONFIRMATION_REQUIRED",
            "Hiring a candidate requires explicit human confirmation (human_confirmed=true).",
        )


def event_type_for_status(target_status: str) -> str:
    """Map target candidate status to its Shared Contract v1 Outbox event type."""
    if target_status == "complete":
        return "candidate.completed"
    if target_status == "handoff":
        return "handoff.requested"
    return "candidate.updated"
