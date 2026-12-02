"""Deterministic conversation engine that mirrors the provider system-prompt policy.

Used to (1) generate realistic transcripts in mock mode and (2) test conversation policy in both
languages without any network. Real calls are run by the provider's LLM using app/agent/prompt.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import Enum
from zoneinfo import ZoneInfo

from app.agent.scripts import format_when, greeting_for_hour, t
from app.domain.enums import CustomerInterest, LanguageMode, MortgageStatus
from app.qualification import nlu
from app.voice.base import TranscriptTurn


class Stage(str, Enum):
    IDENTITY = "identity"
    MORTGAGE_STATUS = "mortgage_status"
    BANK = "bank"
    DURATION = "duration"
    REMAINING = "remaining"
    INSTALLMENT = "installment"
    RATE = "rate"
    INTEREST_TYPE = "interest_type"
    INTEREST = "interest"
    CONSENT = "consent"
    CALLBACK_TIME = "callback_time"
    BUSY_CALLBACK = "busy_callback"
    ENDED = "ended"


INFO_STAGES = [Stage.BANK, Stage.DURATION, Stage.REMAINING, Stage.INSTALLMENT, Stage.RATE, Stage.INTEREST_TYPE]


@dataclass
class EngineState:
    stage: Stage = Stage.IDENTITY
    language: str = "id"
    slots: dict = field(default_factory=dict)
    answered: set = field(default_factory=set)  # stages answered (value, unknown or skipped)
    clarify_counts: dict = field(default_factory=dict)
    decline_count: int = 0
    silence_count: int = 0
    end_reason: str | None = None  # completed|dnc|wrong_person|no_mortgage|not_interested|callback|declined|silence
    callback_at: datetime | None = None
    wants_human: bool = False
    language_switched: bool = False


class ConversationEngine:
    def __init__(
        self,
        *,
        customer_name: str,
        company_name: str,
        agent_name: str,
        language_mode: LanguageMode | str = LanguageMode.AUTO,
        now: datetime | None = None,
        tz_name: str = "Asia/Jakarta",
    ) -> None:
        self.customer_name = customer_name
        self.company = company_name
        self.agent = agent_name
        self.mode = LanguageMode(language_mode)
        self.tz = ZoneInfo(tz_name)
        self.tz_name = tz_name
        self.now = (now or datetime.now(self.tz)).astimezone(self.tz)
        self.state = EngineState(language="en" if self.mode == LanguageMode.EN else "id")
        self.transcript: list[TranscriptTurn] = []
        self._clock_ms = 0

    # ------------------------------------------------------------------ public API
    @property
    def ended(self) -> bool:
        return self.state.stage == Stage.ENDED

    def opening(self) -> str:
        lang = self.state.language
        text = t("opening", lang, greeting=greeting_for_hour(self.now.hour, lang), name=self.customer_name,
                 agent=self.agent, company=self.company)
        self._say(text)
        return text

    def respond(self, customer_text: str) -> str:
        if self.ended:
            return ""
        self._hear(customer_text)
        reply = self._respond(customer_text or "")
        self._say(reply)
        return reply

    # ------------------------------------------------------------------ internals
    def _hear(self, text: str) -> None:
        self._clock_ms += 2500 + 60 * len(text)
        self.transcript.append(TranscriptTurn(role="customer", text=text, timestamp_ms=self._clock_ms))

    def _say(self, text: str) -> None:
        self._clock_ms += 1500 + 55 * len(text)
        self.transcript.append(TranscriptTurn(role="agent", text=text, timestamp_ms=self._clock_ms))

    def _l(self) -> str:
        return self.state.language

    def _t(self, key: str, **kw: str) -> str:
        kw.setdefault("company", self.company)
        kw.setdefault("agent", self.agent)
        return t(key, self._l(), **kw)

    def _end(self, reason: str, text: str) -> str:
        self.state.end_reason = reason
        self.state.stage = Stage.ENDED
        return text

    def _update_language(self, text: str) -> str | None:
        """Returns a short switch acknowledgement when language changes."""
        explicit = nlu.explicit_language_request(text)
        current = self.state.language
        target: str | None = None
        if explicit and explicit != current:
            target = explicit
        elif self.mode == LanguageMode.AUTO and not explicit:
            detected = nlu.detect_language(text)
            words = len(text.split())
            if detected and detected != current and words >= 3:
                target = detected
        if target:
            self.state.language = target
            self.state.language_switched = True
            if explicit:
                return t("language_switch_en" if target == "en" else "language_switch_id", target)
        return None

    def _question(self, stage: Stage) -> str:
        key = stage.value
        return self._t(key)

    def _next_info_stage(self) -> Stage:
        for st in INFO_STAGES:
            if st not in self.state.answered:
                return st
        return Stage.INTEREST

    def _ask(self, stage: Stage, prefix: str = "") -> str:
        self.state.stage = stage
        q = self._question(stage)
        return f"{prefix} {q}".strip()

    def _clarify(self, stage: Stage) -> bool:
        """True if we may re-ask (first time), False if we already clarified."""
        n = self.state.clarify_counts.get(stage, 0)
        self.state.clarify_counts[stage] = n + 1
        return n == 0

    def _default_callback(self) -> datetime:
        d = self.now.date() + timedelta(days=1)
        while d.weekday() == 6:
            d += timedelta(days=1)
        return datetime.combine(d, time(10, 0), tzinfo=self.tz)

    def _opportunistic(self, text: str) -> None:
        s = self.state.slots
        bank = nlu.parse_bank(text)
        if bank and "bank" not in s:
            s["bank"] = bank
            self.state.answered.add(Stage.BANK)
        rate = nlu.parse_rate(text)
        if rate is not None and "rate" not in s:
            s["rate"] = rate
            self.state.answered.add(Stage.RATE)
        itype = nlu.parse_interest_type(text)
        if itype and "interest_type" not in s:
            s["interest_type"] = itype
            self.state.answered.add(Stage.INTEREST_TYPE)
        money = nlu.parse_money_idr(text)
        if money and "installment" not in s and self.state.stage in (Stage.INSTALLMENT, Stage.BANK, Stage.DURATION):
            s["installment"] = money
            self.state.answered.add(Stage.INSTALLMENT)

    def _respond(self, text: str) -> str:
        st = self.state
        norm_text = nlu.norm(text)

        # --- silence
        if not norm_text:
            st.silence_count += 1
            if st.silence_count >= 2:
                return self._end("silence", self._t("closing_silence"))
            return f"{self._t('silence_prompt')} {self._question(st.stage) if st.stage != Stage.IDENTITY else ''}".strip()
        st.silence_count = 0

        switch_ack = self._update_language(text)
        intents = nlu.detect_intents(text)
        prefix = switch_ack or ""

        # --- hard stops
        if intents.dnc:
            st.slots["do_not_contact"] = True
            return self._end("dnc", self._t("closing_dnc"))
        if intents.wrong_person and st.stage == Stage.IDENTITY:
            return self._end("wrong_person", self._t("closing_wrong_person"))

        # --- busy / driving -> offer callback (any stage before closing)
        if (intents.busy or intents.driving) and st.stage not in (Stage.CALLBACK_TIME, Stage.BUSY_CALLBACK):
            when = nlu.parse_callback_time(text, self.now, self.tz_name)
            if when:
                return self._confirm_callback(when)
            st.stage = Stage.BUSY_CALLBACK
            return f"{prefix} {self._t('driving_callback' if intents.driving else 'busy_callback')}".strip()

        # --- human request
        if intents.wants_human and st.stage not in (Stage.CALLBACK_TIME, Stage.BUSY_CALLBACK):
            st.wants_human = True
            st.slots["follow_up_consent"] = True
            return self._ask(Stage.CALLBACK_TIME, f"{prefix} {self._t('human_handoff')}")

        # --- explicit disinterest mid-qualification: respect it, close politely (no pressure)
        if intents.not_interested and st.stage in (Stage.MORTGAGE_STATUS, *INFO_STAGES):
            st.slots["interest"] = CustomerInterest.NOT_INTERESTED
            return self._end("not_interested", f"{prefix} {self._t('closing_not_interested')}".strip())

        # --- side questions: answer, then re-ask the current question
        side = []
        if intents.asks_is_ai:
            side.append(self._t("is_ai"))
        if intents.asks_who:
            side.append(self._t("who"))
        if intents.asks_why:
            side.append(self._t("why_contacted"))
        if intents.asks_guarantee:
            side.append(self._t("guarantee"))
        elif intents.asks_rate:
            side.append(self._t("rate_question"))
        if side:
            side_text = " ".join([prefix] + side).strip()
            if st.stage == Stage.IDENTITY:
                return f"{side_text} {self._time_reask()}"
            # If the side question came with no answer for the current stage, just re-ask.
            if not self._stage_has_answer(st.stage, text):
                return f"{side_text} {self._question(st.stage)}"
            prefix = side_text

        handler = getattr(self, f"_on_{st.stage.value}")
        reply = handler(text, intents)
        return f"{prefix} {reply}".strip()

    def _time_reask(self) -> str:
        return {"id": "Apakah Bapak/Ibu berkenan meluangkan waktu sekitar 2–3 menit?",
                "en": "Would you have two or three minutes to talk?"}[self._l()]

    def _stage_has_answer(self, stage: Stage, text: str) -> bool:
        if stage == Stage.BANK:
            return nlu.parse_bank(text) is not None
        if stage in (Stage.DURATION, Stage.REMAINING):
            return nlu.parse_years(text, self.now.year) is not None
        if stage == Stage.INSTALLMENT:
            return nlu.parse_money_idr(text) is not None
        if stage == Stage.RATE:
            return nlu.parse_rate(text) is not None
        if stage == Stage.INTEREST_TYPE:
            return nlu.parse_interest_type(text) is not None
        if stage == Stage.MORTGAGE_STATUS:
            return nlu.parse_mortgage_status(text) is not None and not nlu.detect_intents(text).asks_why
        if stage == Stage.INTEREST:
            ci = nlu.classify_interest(text)
            return ci is not None and ci not in (CustomerInterest.NEEDS_MORE_INFORMATION,)
        return False

    # ------------------------------------------------------------------ stage handlers
    def _on_identity(self, text: str, intents: nlu.Intents) -> str:
        yn = nlu.yes_no(text)
        if nlu.classify_interest(text) == CustomerInterest.NOT_INTERESTED:
            self.state.slots["interest"] = CustomerInterest.NOT_INTERESTED
            return self._end("not_interested", self._t("closing_not_interested"))
        if yn is True:
            return self._ask(Stage.MORTGAGE_STATUS, self._t("ack"))
        if yn is False:
            return self._end("declined", self._t("closing_declined_talk"))
        if self._clarify(Stage.IDENTITY):
            return f"{self._t('repeat')} {self._time_reask()}"
        return self._end("declined", self._t("closing_declined_talk"))

    def _on_mortgage_status(self, text: str, intents: nlu.Intents) -> str:
        status = nlu.parse_mortgage_status(text)
        s = self.state.slots
        if status == MortgageStatus.ACTIVE_MORTGAGE:
            s["mortgage_status"] = status
            self._opportunistic(text)
            return self._ask(self._next_info_stage(), self._t("ack"))
        if status in (MortgageStatus.NO_ACTIVE_MORTGAGE, MortgageStatus.MORTGAGE_PAID_OFF):
            s["mortgage_status"] = status
            return self._end("no_mortgage", self._t("closing_no_mortgage"))
        if status == MortgageStatus.DECLINED_TO_ANSWER:
            s["mortgage_status"] = status
            return self._end("declined", self._t("closing_not_interested"))
        if self._clarify(Stage.MORTGAGE_STATUS):
            return self._t("mortgage_clarify")
        s["mortgage_status"] = MortgageStatus.UNCERTAIN
        return self._end("no_mortgage", self._t("closing_not_interested"))

    def _info_answer(self, stage: Stage, value, text: str, intents: nlu.Intents, slot: str) -> str:
        st = self.state
        if value is not None:
            st.slots[slot] = value
            st.answered.add(stage)
            self._opportunistic(text)
            return self._ask(self._next_info_stage(), self._t("ack"))
        if intents.unknown:
            st.answered.add(stage)
            st.slots.setdefault(f"{slot}_unknown", True)
            return self._ask(self._next_info_stage(), self._t("ack_unknown"))
        if intents.declined:
            st.answered.add(stage)
            st.decline_count += 1
            if st.decline_count >= 2:
                st.answered.update(INFO_STAGES)  # customer uncomfortable: skip the rest
            return self._ask(self._next_info_stage(), self._t("ack_skip"))
        if self._clarify(stage):
            return f"{self._t('repeat')} {self._question(stage)}"
        st.answered.add(stage)
        return self._ask(self._next_info_stage(), self._t("ack_skip"))

    def _on_bank(self, text, intents):
        return self._info_answer(Stage.BANK, nlu.parse_bank(text), text, intents, "bank")

    def _on_duration(self, text, intents):
        return self._info_answer(Stage.DURATION, nlu.parse_years(text, self.now.year), text, intents, "duration")

    def _on_remaining(self, text, intents):
        return self._info_answer(Stage.REMAINING, nlu.parse_years(text, None), text, intents, "remaining")

    def _on_installment(self, text, intents):
        return self._info_answer(Stage.INSTALLMENT, nlu.parse_money_idr(text), text, intents, "installment")

    def _on_rate(self, text, intents):
        return self._info_answer(Stage.RATE, nlu.parse_rate(text), text, intents, "rate")

    def _on_interest_type(self, text, intents):
        return self._info_answer(Stage.INTEREST_TYPE, nlu.parse_interest_type(text), text, intents, "interest_type")

    def _on_interest(self, text: str, intents: nlu.Intents) -> str:
        ci = nlu.classify_interest(text)
        s = self.state.slots
        if ci is None:
            if self._clarify(Stage.INTEREST):
                return f"{self._t('repeat')} {self._question(Stage.INTEREST)}"
            ci = CustomerInterest.MAYBE
        s["interest"] = ci
        if ci == CustomerInterest.NOT_INTERESTED:
            return self._end("not_interested", self._t("closing_not_interested"))
        if ci in (CustomerInterest.MAYBE, CustomerInterest.NEEDS_MORE_INFORMATION):
            return self._ask(Stage.CONSENT, self._t("maybe_explain"))
        return self._ask(Stage.CONSENT, self._t("ack"))

    def _on_consent(self, text: str, intents: nlu.Intents) -> str:
        when = nlu.parse_callback_time(text, self.now, self.tz_name)
        yn = nlu.yes_no(text)
        if yn is True or (when and yn is not False):
            self.state.slots["follow_up_consent"] = True
            if when:
                return self._close_interested(when)
            return self._ask(Stage.CALLBACK_TIME, self._t("ack"))
        if yn is False:
            self.state.slots["follow_up_consent"] = False
            return self._end("completed", self._t("closing_no_consent"))
        if self._clarify(Stage.CONSENT):
            return f"{self._t('repeat')} {self._question(Stage.CONSENT)}"
        self.state.slots["follow_up_consent"] = False
        return self._end("completed", self._t("closing_no_consent"))

    def _on_callback_time(self, text: str, intents: nlu.Intents) -> str:
        when = nlu.parse_callback_time(text, self.now, self.tz_name)
        if when is None and nlu.norm(text) and any(w in nlu.norm(text) for w in ["terserah", "kapan saja", "anytime", "any time", "whenever"]):
            when = self._default_callback()
        if when is None:
            if self._clarify(Stage.CALLBACK_TIME):
                return f"{self._t('repeat')} {self._question(Stage.CALLBACK_TIME)}"
            return self._close_interested(None)
        return self._close_interested(when)

    def _on_busy_callback(self, text: str, intents: nlu.Intents) -> str:
        when = nlu.parse_callback_time(text, self.now, self.tz_name)
        if when is None:
            self.state.slots["callback_requested"] = True
            return self._end("callback", self._t("callback_unspecified"))
        return self._confirm_callback(when)

    def _on_ended(self, text, intents):  # pragma: no cover
        return ""

    def _confirm_callback(self, when: datetime) -> str:
        self.state.callback_at = when
        self.state.slots["callback_requested"] = True
        self.state.slots["callback_time"] = when
        return self._end("callback", self._t("callback_confirm", when=format_when(when, self._l())))

    def _close_interested(self, when: datetime | None) -> str:
        if when:
            self.state.slots["callback_time"] = when
            self.state.callback_at = when
            clause = (f"pada {format_when(when, 'id')} " if self._l() == "id" else f"on {format_when(when, 'en')} ")
        else:
            clause = "sesuai waktu yang disepakati " if self._l() == "id" else "at a convenient time "
        return self._end("completed", self._t("closing_interested", when_clause=clause))


def run_script(
    customer_turns: list[str],
    *,
    customer_name: str,
    company_name: str = "Agent99 Mortgage Advisory",
    agent_name: str = "Sari",
    language_mode: LanguageMode | str = LanguageMode.AUTO,
    now: datetime | None = None,
    tz_name: str = "Asia/Jakarta",
) -> ConversationEngine:
    """Play scripted customer turns against the engine until it ends or turns run out."""
    eng = ConversationEngine(customer_name=customer_name, company_name=company_name, agent_name=agent_name,
                             language_mode=language_mode, now=now, tz_name=tz_name)
    eng.opening()
    for turn in customer_turns:
        if eng.ended:
            break
        eng.respond(turn)
    return eng
