"""Map extraction + final call status to a business call outcome."""
from __future__ import annotations

from app.domain.enums import CallOutcome, CallStatus, CustomerInterest, MortgageStatus
from app.qualification.schemas import ExtractionResult

POSITIVE = (
    CustomerInterest.HIGHLY_INTERESTED,
    CustomerInterest.INTERESTED,
    CustomerInterest.MAYBE,
    CustomerInterest.NEEDS_MORE_INFORMATION,
)


def outcome_from_status(call_status: CallStatus, end_reason: str | None) -> CallOutcome | None:
    """Outcome for calls that never became a conversation (None if a conversation happened)."""
    if end_reason == "voicemail":
        return CallOutcome.VOICEMAIL
    if call_status == CallStatus.NO_ANSWER:
        return CallOutcome.NO_ANSWER
    if call_status == CallStatus.BUSY:
        return CallOutcome.BUSY
    if call_status in (CallStatus.FAILED, CallStatus.CANCELED):
        return CallOutcome.FAILED
    return None


def determine_outcome(x: ExtractionResult | None, call_status: CallStatus, end_reason: str | None) -> CallOutcome:
    pre = outcome_from_status(call_status, end_reason)
    if pre is not None:
        return pre
    if x is None:
        return CallOutcome.PENDING
    if x.do_not_contact:
        return CallOutcome.DO_NOT_CONTACT
    if x.wrong_person:
        return CallOutcome.WRONG_PERSON
    if x.mortgage_status in (MortgageStatus.NO_ACTIVE_MORTGAGE, MortgageStatus.MORTGAGE_PAID_OFF):
        return CallOutcome.NO_ACTIVE_MORTGAGE
    if x.customer_interest == CustomerInterest.NOT_INTERESTED:
        return CallOutcome.NOT_INTERESTED
    if x.customer_interest in POSITIVE and x.follow_up_consent:
        return CallOutcome.QUALIFIED_LEAD
    if x.wants_human and x.follow_up_consent:
        return CallOutcome.QUALIFIED_LEAD
    if x.callback_requested:
        return CallOutcome.CALLBACK_REQUESTED
    if x.customer_interest in POSITIVE:
        return CallOutcome.INTERESTED
    if x.declined_conversation:
        return CallOutcome.NOT_INTERESTED
    return CallOutcome.INCOMPLETE
