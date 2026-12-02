"""Shared domain enums. String values are part of the API contract (docs/API_CONTRACT.md §3)."""
from enum import Enum


class MortgageStatus(str, Enum):
    ACTIVE_MORTGAGE = "ACTIVE_MORTGAGE"
    NO_ACTIVE_MORTGAGE = "NO_ACTIVE_MORTGAGE"
    MORTGAGE_PAID_OFF = "MORTGAGE_PAID_OFF"
    UNCERTAIN = "UNCERTAIN"
    DECLINED_TO_ANSWER = "DECLINED_TO_ANSWER"
    UNKNOWN = "UNKNOWN"


class CustomerInterest(str, Enum):
    HIGHLY_INTERESTED = "HIGHLY_INTERESTED"
    INTERESTED = "INTERESTED"
    MAYBE = "MAYBE"
    NOT_INTERESTED = "NOT_INTERESTED"
    NEEDS_MORE_INFORMATION = "NEEDS_MORE_INFORMATION"
    UNKNOWN = "UNKNOWN"


class InterestType(str, Enum):
    FIXED = "FIXED"
    FLOATING = "FLOATING"
    MIXED = "MIXED"
    UNKNOWN = "UNKNOWN"


class LeadCategory(str, Enum):
    HOT = "HOT"
    WARM = "WARM"
    COLD = "COLD"
    UNSCORED = "UNSCORED"


class CallStatus(str, Enum):
    QUEUED = "QUEUED"
    INITIATED = "INITIATED"
    RINGING = "RINGING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    NO_ANSWER = "NO_ANSWER"
    BUSY = "BUSY"
    FAILED = "FAILED"
    CANCELED = "CANCELED"

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_CALL_STATUSES


TERMINAL_CALL_STATUSES = frozenset(
    {CallStatus.COMPLETED, CallStatus.NO_ANSWER, CallStatus.BUSY, CallStatus.FAILED, CallStatus.CANCELED}
)

# Ordering used to reject out-of-order webhook events (a lower rank never overwrites a higher one).
CALL_STATUS_RANK = {
    CallStatus.QUEUED: 0,
    CallStatus.INITIATED: 1,
    CallStatus.RINGING: 2,
    CallStatus.IN_PROGRESS: 3,
    CallStatus.COMPLETED: 9,
    CallStatus.NO_ANSWER: 9,
    CallStatus.BUSY: 9,
    CallStatus.FAILED: 9,
    CallStatus.CANCELED: 9,
}


class CallOutcome(str, Enum):
    QUALIFIED_LEAD = "QUALIFIED_LEAD"
    INTERESTED = "INTERESTED"
    NOT_INTERESTED = "NOT_INTERESTED"
    NO_ACTIVE_MORTGAGE = "NO_ACTIVE_MORTGAGE"
    CALLBACK_REQUESTED = "CALLBACK_REQUESTED"
    DO_NOT_CONTACT = "DO_NOT_CONTACT"
    NO_ANSWER = "NO_ANSWER"
    BUSY = "BUSY"
    VOICEMAIL = "VOICEMAIL"
    FAILED = "FAILED"
    INCOMPLETE = "INCOMPLETE"
    WRONG_PERSON = "WRONG_PERSON"
    PENDING = "PENDING"


class ContactEligibility(str, Enum):
    ELIGIBLE = "ELIGIBLE"
    PENDING_CONSENT = "PENDING_CONSENT"
    DO_NOT_CONTACT = "DO_NOT_CONTACT"
    INVALID_NUMBER = "INVALID_NUMBER"


class CampaignStatus(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    STOPPED = "STOPPED"
    COMPLETED = "COMPLETED"


class CampaignLeadStatus(str, Enum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    IN_PROGRESS = "IN_PROGRESS"
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    CALLBACK_SCHEDULED = "CALLBACK_SCHEDULED"
    DONE = "DONE"
    EXCLUDED = "EXCLUDED"


class LanguageMode(str, Enum):
    AUTO = "auto"
    ID = "id"
    EN = "en"


class UserRole(str, Enum):
    ADMIN = "admin"
    SUPERVISOR = "supervisor"
    SALES_AGENT = "sales_agent"
    VIEWER = "viewer"


class FollowUpStatus(str, Enum):
    NEW = "NEW"
    ASSIGNED = "ASSIGNED"
    CONTACTED = "CONTACTED"
    CONSULTATION_SCHEDULED = "CONSULTATION_SCHEDULED"
    CONSULTATION_DONE = "CONSULTATION_DONE"
    CONVERTED = "CONVERTED"
    LOST = "LOST"


class CallbackStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELED = "CANCELED"
    MISSED = "MISSED"


class CallbackType(str, Enum):
    AI_RECALL = "AI_RECALL"
    HUMAN_CONSULTATION = "HUMAN_CONSULTATION"


class ConsentType(str, Enum):
    TELEMARKETING_CALL = "TELEMARKETING_CALL"
    AI_CALL = "AI_CALL"
    FOLLOW_UP_CONTACT = "FOLLOW_UP_CONTACT"
    RECORDING = "RECORDING"


class ConsentStatus(str, Enum):
    GRANTED = "GRANTED"
    REVOKED = "REVOKED"
    NONE = "NONE"


class WebhookProcessingStatus(str, Enum):
    RECEIVED = "RECEIVED"
    PROCESSED = "PROCESSED"
    DUPLICATE = "DUPLICATE"
    IGNORED = "IGNORED"
    FAILED = "FAILED"


class EventType(str, Enum):
    CALL_INITIATED = "call_initiated"
    CALL_RINGING = "call_ringing"
    CALL_ANSWERED = "call_answered"
    CALL_COMPLETED = "call_completed"
    CALL_FAILED = "call_failed"
    CALL_ENDED = "call_ended"
    TRANSCRIPT_AVAILABLE = "transcript_available"
    RECORDING_AVAILABLE = "recording_available"
