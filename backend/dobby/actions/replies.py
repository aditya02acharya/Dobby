"""What the agent is told about an action."""

from dobby.contract import Action, ActionStatus
from dobby.tools.base import outside


def reply(action: Action) -> str:
    """What happened and what it may do next, for any status."""
    match action.status:
        case ActionStatus.PROPOSED:
            text = (
                "waits for a person to decide. Nothing has been sent or changed. Continue with "
                "work that does not depend on it, and do not propose it again."
            )
        case ActionStatus.APPROVED:
            text = "is approved and has not been carried out yet."
        case ActionStatus.DENIED:
            text = (
                f"was refused by {action.decided_by}, and nothing happened. Do not try to reach "
                "the same effect in another way."
            )
        case ActionStatus.VOIDED:
            text = f"no longer counts, and nothing happened. {action.receipt}"
        case ActionStatus.EXPIRED:
            text = (
                f"expired, and nothing happened. {action.receipt} Propose it again if it is "
                "still needed."
            )
        case ActionStatus.EXECUTING:
            text = "is being carried out now. Do not repeat it."
        case ActionStatus.CONFIRMED:
            text = f"was carried out once and must not be repeated.\n{_receipt(action)}"
        case ActionStatus.FAILED:
            text = f"did not happen.\n{_receipt(action)}"
        case ActionStatus.UNKNOWN:
            text = (
                "may or may not have happened. Do not repeat it. A person has been asked to find "
                f"out.\n{_receipt(action)}"
            )
    # The prompts tell the agent to go by the exact word, such as "confirmed" or "unknown".
    lines = [f"{action.status}: {action.title} ({action.id}) {text}"]
    if action.guidance:
        lines.append(f"{action.decided_by} says: {action.guidance}")
    return "\n".join(lines)


def _receipt(action: Action) -> str:
    """A receipt quotes the other side, whose words are data like any other text from outside."""
    return outside(f"receipt of {action.id}", action.receipt)
