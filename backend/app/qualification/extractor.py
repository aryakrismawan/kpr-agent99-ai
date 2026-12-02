"""Transcript -> ExtractionResult.

* Rules extractor: deterministic, bilingual, always available.
* LLM extractor (Claude, structured JSON output): used when EXTRACTION_MODE is llm/auto and an
  ANTHROPIC_API_KEY is configured. Any failure falls back to rules and is recorded in
  `extraction_errors`. LLM values without a verbatim transcript quote are dropped (never invent).
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.domain.enums import CallOutcome, CallStatus, CustomerInterest, InterestType, MortgageStatus
from app.qualification import nlu
from app.qualification.outcome import determine_outcome
from app.qualification.schemas import ExtractionResult
from app.voice.base import TranscriptTurn

log = logging.getLogger(__name__)

# Order matters: more specific topics first. Patterns are matched against the agent's last question.
TOPIC_PATTERNS: list[tuple[str, list[str]]] = [
    ("busy_callback", ["hubungi kembali", "call you back", "better time for us", "good time to call you back",
                       "menghubungi kembali"]),
    ("callback_time", ["kapan waktu", "when would be", "convenient time", "jam berapa", "what time"]),
    ("consent", ["bersedia dihubungi", "willing to be contacted", "contacted by one of our consultants",
                 "konsultan kami untuk", "consultant to contact you", "consultant to call you"]),
    ("interest", ["tertarik untuk mempertimbangkan", "interested in exploring", "would you be interested",
                  "apakah bapak/ibu tertarik", "tertarik untuk"]),
    ("interest_type", ["floating"]),
    ("rate", ["suku bunga kpr yang", "mengetahui suku bunga", "know the current interest rate",
              "interest rate on your mortgage", "current interest rate", "suku bunga saat ini", "bunganya berapa"]),
    ("installment", ["cicilan per bulan", "monthly installment", "cicilan bulanan", "monthly payment"]),
    ("balance", ["sisa pokok", "outstanding balance", "sisa pinjaman", "remaining balance"]),
    ("remaining", ["berapa lama lagi", "how much longer", "remaining term", "left on the mortgage", "sisa tenor"]),
    ("duration", ["sudah berjalan berapa lama", "how long has", "running so far", "how long have you had",
                  "sudah berapa lama"]),
    ("bank", ["bank mana", "which bank"]),
    ("mortgage_status", ["kpr yang sedang berjalan", "active mortgage", "masih memiliki kpr", "cicilan rumah",
                         "home loan", "masih punya kpr"]),
    ("time_ask", ["2–3 menit", "2-3 menit", "meluangkan waktu", "two or three minutes", "minutes to talk",
                  "a few minutes"]),
    ("identity", ["berbicara dengan", "speaking with"]),
]


def detect_topic(agent_text: str) -> str | None:
    text = nlu.norm(agent_text)
    sentences = [s.strip() for s in re.split(r"(?<=[?.!])\s+", text) if s.strip()]
    questions = [s for s in sentences if s.endswith("?")] or sentences[-1:]
    for candidate in (questions[-1] if questions else "", text):
        for topic, patterns in TOPIC_PATTERNS:
            if topic == "interest_type":
                if "fixed" in candidate and "floating" in candidate:
                    return topic
                continue
            if any(p in candidate for p in patterns):
                return topic
    return None


def _segments(transcript: list[TranscriptTurn]) -> list[tuple[str | None, str]]:
    """[(topic of preceding agent question, concatenated customer answer)]"""
    out: list[tuple[str | None, str]] = []
    topic: str | None = None
    buf: list[str] = []
    for turn in transcript:
        if turn.role == "agent":
            if buf:
                out.append((topic, " ".join(buf)))
                buf = []
            topic = detect_topic(turn.text)
        else:
            buf.append(turn.text)
    if buf:
        out.append((topic, " ".join(buf)))
    return out


def _conf(answer: str) -> float:
    return 0.65 if nlu.is_approximate(answer) or nlu.detect_intents(answer).unknown else 0.9


def _fmt_idr(v: int) -> str:
    if v >= 1_000_000:
        return f"Rp{v / 1_000_000:.1f}M".replace(".0M", "M")
    return f"Rp{v:,}"


def build_summary(x: ExtractionResult, tz_name: str = "Asia/Jakarta") -> str:
    if x.do_not_contact:
        return "Customer asked not to be contacted again; number added to the Do Not Contact list."
    if x.wrong_person:
        return "Wrong person / wrong number; customer data should be reviewed."
    parts: list[str] = []
    if x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE:
        details = []
        if x.mortgage_bank:
            details.append(f"with {x.mortgage_bank}")
        if x.mortgage_duration_years is not None:
            details.append(f"running ~{x.mortgage_duration_years:g} yrs")
        if x.remaining_tenure_years is not None:
            details.append(f"~{x.remaining_tenure_years:g} yrs remaining")
        if x.monthly_installment:
            details.append(f"installment ~{_fmt_idr(x.monthly_installment)}/month")
        if x.interest_rate is not None:
            details.append(f"rate ~{x.interest_rate:g}%")
        if x.interest_type != InterestType.UNKNOWN:
            details.append(f"{x.interest_type.value.lower()} rate")
        parts.append("Customer has an active mortgage" + (f" ({', '.join(details)})" if details else "") + ".")
    elif x.mortgage_status == MortgageStatus.MORTGAGE_PAID_OFF:
        parts.append("Customer's mortgage is already paid off.")
    elif x.mortgage_status == MortgageStatus.NO_ACTIVE_MORTGAGE:
        parts.append("Customer does not have an active mortgage.")
    elif x.mortgage_status in (MortgageStatus.UNCERTAIN, MortgageStatus.DECLINED_TO_ANSWER):
        parts.append("Mortgage status unclear or not shared.")
    if x.customer_interest != CustomerInterest.UNKNOWN:
        parts.append(f"Interest: {x.customer_interest.value.replace('_', ' ').lower()}.")
    if x.wants_human:
        parts.append("Asked to speak with a human consultant.")
    if x.follow_up_consent:
        when = ""
        if x.preferred_callback_time:
            when = " at " + x.preferred_callback_time.astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d %H:%M WIB")
        parts.append(f"Agreed to a consultant follow-up{when}.")
    elif x.follow_up_consent is False:
        parts.append("Declined consultant follow-up.")
    if x.callback_requested and not x.follow_up_consent:
        when = ""
        if x.preferred_callback_time:
            when = " for " + x.preferred_callback_time.astimezone(ZoneInfo(tz_name)).strftime("%Y-%m-%d %H:%M WIB")
        parts.append(f"Customer was busy and requested a callback{when}.")
    if x.declined_conversation and not parts:
        parts.append("Customer declined to continue the conversation.")
    return " ".join(parts) or "Conversation ended before qualification information was collected."


def extract_rules(
    transcript: list[TranscriptTurn],
    *,
    reference_time: datetime,
    language_hint: str | None = None,
    customer_name: str | None = None,
    tz_name: str = "Asia/Jakarta",
) -> ExtractionResult:
    x = ExtractionResult(customer_name=customer_name, extraction_method="rules")
    fc: dict[str, float] = {}
    ev: dict[str, str] = {}
    customer_turns = [t.text for t in transcript if t.role == "customer" and t.text.strip()]
    ref_year = reference_time.year

    def put(field: str, value: Any, answer: str, conf: float | None = None) -> None:
        if value is None:
            return
        setattr(x, field, value)
        fc[field] = conf if conf is not None else _conf(answer)
        ev[field] = answer[:300]

    for topic, answer in _segments(transcript):
        intents = nlu.detect_intents(answer)
        if intents.dnc:
            put("do_not_contact", True, answer, 0.95)
        if intents.wants_human:
            put("wants_human", True, answer, 0.9)
        if intents.not_interested and topic not in ("interest", "consent", "callback_time", "busy_callback"):
            put("customer_interest", CustomerInterest.NOT_INTERESTED, answer, 0.9)
        if topic in ("identity", "time_ask", None):
            if intents.wrong_person:
                put("wrong_person", True, answer, 0.9)
            elif intents.busy or intents.driving:
                put("callback_requested", True, answer, 0.9)
                put("preferred_callback_time", nlu.parse_callback_time(answer, reference_time, tz_name), answer)
            elif topic is not None:
                ci = nlu.classify_interest(answer)
                if ci == CustomerInterest.NOT_INTERESTED:
                    put("customer_interest", ci, answer)
                    put("declined_conversation", True, answer)
                elif nlu.yes_no(answer) is False:
                    put("declined_conversation", True, answer)
        elif topic == "mortgage_status":
            put("mortgage_status", nlu.parse_mortgage_status(answer), answer)
            put("mortgage_bank", nlu.parse_bank(answer), answer, 0.7)
        elif topic == "bank":
            put("mortgage_bank", nlu.parse_bank(answer), answer)
        elif topic == "duration":
            put("mortgage_duration_years", nlu.parse_years(answer, ref_year), answer)
        elif topic == "remaining":
            put("remaining_tenure_years", nlu.parse_years(answer, None), answer)
        elif topic == "installment":
            put("monthly_installment", nlu.parse_money_idr(answer), answer)
        elif topic == "balance":
            put("outstanding_balance", nlu.parse_money_idr(answer), answer)
        elif topic == "rate":
            put("interest_rate", nlu.parse_rate(answer), answer)
            put("interest_type", nlu.parse_interest_type(answer), answer, 0.7)
        elif topic == "interest_type":
            put("interest_type", nlu.parse_interest_type(answer), answer)
        elif topic == "interest":
            ci = nlu.classify_interest(answer)
            put("customer_interest", ci, answer)
            inst, rate = nlu.motivation(answer)
            if ci == CustomerInterest.NOT_INTERESTED:
                put("interested_in_lower_installments", False, answer, 0.7)
                put("interested_in_lower_interest", False, answer, 0.7)
            elif ci is not None:
                if inst:
                    put("interested_in_lower_installments", True, answer)
                if rate:
                    put("interested_in_lower_interest", True, answer)
                if not inst and not rate and ci in (CustomerInterest.HIGHLY_INTERESTED, CustomerInterest.INTERESTED):
                    # Agreed to a proposition explicitly framed as lower rate + lower installments.
                    put("interested_in_lower_installments", True, answer, 0.6)
                    put("interested_in_lower_interest", True, answer, 0.6)
        elif topic == "consent":
            when = nlu.parse_callback_time(answer, reference_time, tz_name)
            yn = nlu.yes_no(answer)
            if yn is True or (when and yn is not False):
                put("follow_up_consent", True, answer)
                put("preferred_callback_time", when, answer)
            elif yn is False:
                put("follow_up_consent", False, answer)
        elif topic == "callback_time":
            put("preferred_callback_time", nlu.parse_callback_time(answer, reference_time, tz_name), answer)
            if x.wants_human and x.follow_up_consent is None:
                put("follow_up_consent", True, answer, 0.8)
        elif topic == "busy_callback":
            put("callback_requested", True, answer, 0.9)
            put("preferred_callback_time", nlu.parse_callback_time(answer, reference_time, tz_name), answer)

    # Opportunistic fills from the whole conversation (lower confidence).
    all_customer = " ".join(customer_turns)
    if x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE:
        if x.mortgage_bank is None:
            put("mortgage_bank", nlu.parse_bank(all_customer), all_customer, 0.6)
        if x.interest_type == InterestType.UNKNOWN:
            put("interest_type", nlu.parse_interest_type(all_customer), all_customer, 0.6)
        if x.interest_rate is None:
            put("interest_rate", nlu.parse_rate(all_customer), all_customer, 0.6)
    if x.wants_human and x.follow_up_consent is None and x.preferred_callback_time is not None:
        put("follow_up_consent", True, all_customer, 0.8)

    # Language
    votes = Counter(filter(None, (nlu.detect_language(t) for t in customer_turns)))
    if votes:
        x.language = votes.most_common(1)[0][0]  # type: ignore[assignment]
    elif language_hint in ("id", "en"):
        x.language = language_hint  # type: ignore[assignment]

    x.field_confidence = fc
    x.evidence = ev
    if not customer_turns:
        x.confidence = 0.0
    else:
        core = [fc.get("mortgage_status", 0.0), fc.get("customer_interest", 0.0)]
        others = list(fc.values()) or [0.4]
        x.confidence = round(min(1.0, 0.5 * (sum(others) / len(others)) + 0.25 * sum(core)), 2)
    x.call_outcome = determine_outcome(x, CallStatus.COMPLETED, None)
    x.summary = build_summary(x, tz_name)
    return x


# --------------------------------------------------------------------------- LLM (Claude)

LLM_SYSTEM = """You extract structured data from a phone conversation between an AI assistant and a customer about \
transferring a home mortgage (KPR Takeover) in Indonesia. The conversation may be in Bahasa Indonesia, English, or both.

Rules:
- Only report what the CUSTOMER actually said. If a value was not stated, use null (or UNKNOWN for enums).
- Approximate answers are fine (e.g. "sekitar 4,5 juta" -> 4500000) but never guess a missing value.
- Money is integer Indonesian Rupiah. Durations are years (18 bulan -> 1.5). Rates are percent numbers.
- For every non-null field, put a short verbatim quote of the customer's words in evidence[field].
- do_not_contact is true only if the customer asked not to be called/contacted again.
- follow_up_consent is true only if the customer agreed to be contacted by a consultant.
- preferred_callback_time: ISO-8601 with +07:00 offset, resolved relative to the reference time given."""

_ENUM = lambda e: {"type": "string", "enum": [m.value for m in e]}  # noqa: E731
_NUM = {"type": ["number", "null"]}
_INT = {"type": ["integer", "null"]}
_STR = {"type": ["string", "null"]}
_BOOL = {"type": ["boolean", "null"]}

LLM_FIELDS: dict[str, Any] = {
    "language": {"type": "string", "enum": ["id", "en", "unknown"]},
    "mortgage_status": _ENUM(MortgageStatus),
    "mortgage_bank": _STR,
    "mortgage_duration_years": _NUM,
    "remaining_tenure_years": _NUM,
    "monthly_installment": _INT,
    "outstanding_balance": _INT,
    "interest_rate": _NUM,
    "interest_type": _ENUM(InterestType),
    "customer_interest": _ENUM(CustomerInterest),
    "interested_in_lower_installments": _BOOL,
    "interested_in_lower_interest": _BOOL,
    "follow_up_consent": _BOOL,
    "preferred_callback_time": _STR,
    "callback_requested": {"type": "boolean"},
    "wants_human": {"type": "boolean"},
    "do_not_contact": {"type": "boolean"},
    "wrong_person": {"type": "boolean"},
    "declined_conversation": {"type": "boolean"},
    "summary": {"type": "string"},
    "confidence": {"type": "number"},
}
LLM_SCHEMA = {
    "type": "object",
    "properties": {
        **LLM_FIELDS,
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"field": {"type": "string"}, "quote": {"type": "string"}},
                "required": ["field", "quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": [*LLM_FIELDS.keys(), "evidence"],
    "additionalProperties": False,
}
QUOTE_REQUIRED = ["mortgage_bank", "mortgage_duration_years", "remaining_tenure_years", "monthly_installment",
                  "outstanding_balance", "interest_rate"]


def _format_transcript(transcript: list[TranscriptTurn]) -> str:
    return "\n".join(f"{'AGENT' if t.role == 'agent' else 'CUSTOMER'}: {t.text}" for t in transcript)


def _quote_in_transcript(quote: str, transcript: list[TranscriptTurn]) -> bool:
    q = nlu.norm(quote).strip(" .,\"'")
    if len(q) < 2:
        return False
    hay = nlu.norm(" ".join(t.text for t in transcript if t.role == "customer"))
    return q in hay


def extract_llm(
    transcript: list[TranscriptTurn], *, settings: Any, reference_time: datetime, customer_name: str | None,
    tz_name: str = "Asia/Jakarta", client: Any = None,
) -> ExtractionResult:
    import anthropic

    client = client or anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=60.0, max_retries=2)
    ref_local = reference_time.astimezone(ZoneInfo(tz_name)).isoformat()
    response = client.beta.messages.create(
        model=settings.EXTRACTION_MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": LLM_SCHEMA}},
        system=LLM_SYSTEM,
        messages=[{
            "role": "user",
            "content": f"Reference time (Asia/Jakarta): {ref_local}\nCustomer name on file: {customer_name or 'unknown'}\n\n"
                       f"<transcript>\n{_format_transcript(transcript)}\n</transcript>",
        }],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("LLM refused extraction")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("LLM output truncated")
    text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), None)
    if not text:
        raise RuntimeError("LLM returned no text block")
    data = json.loads(text)
    evidence = {e["field"]: e["quote"] for e in data.pop("evidence", []) if isinstance(e, dict)}
    if data.get("language") not in ("id", "en"):
        data["language"] = None
    errors: list[str] = []
    for f in QUOTE_REQUIRED:
        if data.get(f) is not None and not (f in evidence and _quote_in_transcript(evidence[f], transcript)):
            errors.append(f"dropped unsupported value for {f}")
            data[f] = None
    if data.get("preferred_callback_time"):
        try:
            data["preferred_callback_time"] = datetime.fromisoformat(data["preferred_callback_time"])
        except ValueError:
            errors.append("invalid preferred_callback_time")
            data["preferred_callback_time"] = None
    conf = float(data.pop("confidence", 0.7) or 0.7)
    x = ExtractionResult(
        **data, customer_name=customer_name, extraction_method="llm", evidence=evidence,
        confidence=max(0.0, min(1.0, conf)), extraction_errors=errors,
        field_confidence={k: 0.85 for k in evidence},
    )
    x.call_outcome = determine_outcome(x, CallStatus.COMPLETED, None)
    if not x.summary:
        x.summary = build_summary(x, tz_name)
    return x


def extract(
    transcript: list[TranscriptTurn],
    *,
    settings: Any = None,
    reference_time: datetime,
    language_hint: str | None = None,
    customer_name: str | None = None,
    tz_name: str = "Asia/Jakarta",
) -> ExtractionResult:
    if settings is not None and getattr(settings, "llm_extraction_enabled", False):
        try:
            return extract_llm(transcript, settings=settings, reference_time=reference_time,
                               customer_name=customer_name, tz_name=tz_name)
        except Exception as exc:  # noqa: BLE001 - fall back to rules on any failure
            log.warning("LLM extraction failed, falling back to rules: %s", type(exc).__name__)
            x = extract_rules(transcript, reference_time=reference_time, language_hint=language_hint,
                              customer_name=customer_name, tz_name=tz_name)
            x.extraction_errors.append(f"llm_failed: {type(exc).__name__}: {str(exc)[:200]}")
            return x
    return extract_rules(transcript, reference_time=reference_time, language_hint=language_hint,
                         customer_name=customer_name, tz_name=tz_name)


__all__ = ["extract", "extract_rules", "extract_llm", "detect_topic", "build_summary", "CallOutcome"]
