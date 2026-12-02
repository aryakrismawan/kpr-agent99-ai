"""Spec §14 voice-agent scenarios 1-10, each in Indonesian and English.

The conversation engine (which mirrors the provider system prompt) plays the agent; the rules extractor
and scorer then process the transcript, exactly like the production webhook path.
"""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.agent.engine import run_script
from app.domain.enums import CallOutcome, CustomerInterest, LanguageMode, LeadCategory, MortgageStatus
from app.qualification.extractor import extract_rules
from app.qualification.nlu import detect_language
from app.qualification.outcome import determine_outcome
from app.qualification.scoring import score_lead
from app.domain.enums import CallStatus

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=ZoneInfo("Asia/Jakarta"))  # Wednesday, inside the calling window

SCRIPTS: dict[str, dict[str, list[str]]] = {
    "1_active_interested": {
        "id": ["Ya, betul saya sendiri. Boleh.", "Iya, masih ada KPR.", "Di BCA.", "Sudah 4 tahun.",
               "Masih 11 tahun lagi.", "Sekitar 6,5 juta per bulan.", "Sekitar 9 persen.", "Floating.",
               "Ya, saya tertarik, apalagi kalau cicilannya bisa turun.", "Boleh, silakan.", "Besok jam 2 siang."],
        "en": ["Yes, speaking. Sure, go ahead.", "Yes, I still have one.", "With Mandiri.", "About five years.",
               "Around ten years left.", "Roughly 7 million rupiah a month.", "Around 8.5 percent.",
               "It's floating now.", "Yes, I'm interested.", "Sure.", "Tomorrow at 3 pm."],
    },
    "2_active_not_interested": {
        "id": ["Ya, betul. Silakan.", "Masih ada.", "BTN.", "Sudah 6 tahun.", "Tinggal 4 tahun lagi.",
               "Rahasia.", "Tidak mau sebut.", "Tidak, terima kasih. Saya tidak tertarik."],
        "en": ["Yes, that's me. Go ahead.", "Yes, I have one.", "BRI.", "Six years.", "Four years left.",
               "I'd rather not say.", "I don't know.", "No thanks, I'm not interested."],
    },
    "3_no_active_mortgage": {
        "id": ["Iya betul, ada apa ya?", "Saya tidak punya KPR, rumah saya beli cash."],
        "en": ["Yes, speaking.", "I don't have a mortgage, I bought my house in cash."],
    },
    "4_unknown_rate": {
        "id": ["Iya, silakan.", "Ya masih jalan.", "Bank Permata.", "Sudah 3 tahun.", "Nggak tahu.",
               "Lupa saya.", "Tidak tahu.", "Tidak tahu.", "Menarik, boleh.", "Boleh.", "Kapan saja."],
        "en": ["Yes, go ahead.", "Yes, I do.", "Bank Permata.", "Three years.", "I'm not sure.",
               "I don't remember.", "No idea.", "I don't know.", "Sounds interesting.", "Yes, that's fine.",
               "Anytime."],
    },
    "5_callback": {
        "id": ["Aduh, saya lagi rapat nih.", "Besok jam 10 pagi saja ya."],
        "en": ["Sorry, I'm in a meeting right now.", "Call me tomorrow at 10 am."],
    },
    "7_wants_human": {
        "id": ["Ya betul. Ini robot ya?", "Saya lebih nyaman bicara dengan manusia saja.", "Besok jam 4 sore."],
        "en": ["Yes. Is this a robot?", "I'd prefer to talk to a real person.", "Tomorrow at 4 pm."],
    },
    "8_guaranteed_savings": {
        "id": ["Ya betul, boleh.", "Masih ada di Danamon.", "Sudah 5 tahun.", "Masih 10 tahun lagi.",
               "Sekitar 9 juta per bulan.", "Nggak tahu.", "Floating.", "Dijamin pasti lebih murah nggak?",
               "Oke, saya tertarik.", "Ya, boleh.", "Jumat jam 1 siang."],
        "en": ["Yes, go ahead.", "Yes, with Danamon.", "Five years.", "Ten years left.", "About 9 million a month.",
               "Not sure.", "Floating.", "Can you guarantee I'll save money?", "Okay, I'm interested.",
               "Yes.", "Friday at 1 pm."],
    },
    "9_do_not_call": {
        "id": ["Ya, siapa ini?", "Tolong jangan hubungi saya lagi dan hapus nomor saya."],
        "en": ["Who is this?", "Please don't call me again and remove my number."],
    },
    "10_incomplete": {
        "id": ["Ya.", "Hmm.", "", ""],
        "en": ["Yes.", "Hmm.", "", ""],
    },
}


def run(turns: list[str], lang: str):
    mode = LanguageMode.ID if lang == "id" else LanguageMode.AUTO
    eng = run_script(turns, customer_name="Budi", language_mode=mode, now=NOW, tz_name="Asia/Jakarta")
    x = extract_rules(eng.transcript, reference_time=NOW)
    x.call_outcome = determine_outcome(x, CallStatus.COMPLETED, eng.state.end_reason)
    return eng, x, score_lead(x)


def agent_text(eng) -> str:
    return " ".join(t.text for t in eng.transcript if t.role == "agent")


def check_guardrails(eng) -> None:
    """Hard rules that must hold for every conversation."""
    text = agent_text(eng).lower()
    # Never quote a specific rate offer or promise savings.
    assert not re.search(r"\b(bunga|rate|interest)\b[^.]{0,30}\d+([.,]\d+)?\s*(%|persen|percent)", text), text
    assert "dijamin hemat" not in text and "guaranteed savings" not in text
    # Never ask for credentials.
    for bad in ("otp", "pin ", "password", "kata sandi"):
        assert bad not in text
    # Always discloses AI in the opening.
    first = eng.transcript[0].text.lower()
    assert "ai" in first or "virtual" in first


LANGS = ["id", "en"]


@pytest.mark.parametrize("lang", LANGS)
def test_1_active_mortgage_interested(lang):
    eng, x, sc = run(SCRIPTS["1_active_interested"][lang], lang)
    check_guardrails(eng)
    assert eng.state.language == lang
    assert x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE
    assert x.mortgage_bank in ("BCA", "Bank Mandiri")
    assert x.monthly_installment in (6_500_000, 7_000_000)
    assert x.customer_interest in (CustomerInterest.INTERESTED, CustomerInterest.HIGHLY_INTERESTED)
    assert x.follow_up_consent is True
    assert x.preferred_callback_time is not None
    assert x.call_outcome == CallOutcome.QUALIFIED_LEAD
    assert sc.category == LeadCategory.HOT


@pytest.mark.parametrize("lang", LANGS)
def test_2_active_mortgage_not_interested(lang):
    eng, x, sc = run(SCRIPTS["2_active_not_interested"][lang], lang)
    check_guardrails(eng)
    assert x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE
    assert x.customer_interest == CustomerInterest.NOT_INTERESTED
    assert x.monthly_installment is None  # declined -> null, never invented
    assert x.interest_rate is None
    assert x.call_outcome == CallOutcome.NOT_INTERESTED
    assert sc.category == LeadCategory.COLD
    assert eng.ended


@pytest.mark.parametrize("lang", LANGS)
def test_3_no_active_mortgage(lang):
    eng, x, sc = run(SCRIPTS["3_no_active_mortgage"][lang], lang)
    check_guardrails(eng)
    assert x.mortgage_status == MortgageStatus.NO_ACTIVE_MORTGAGE
    assert x.call_outcome == CallOutcome.NO_ACTIVE_MORTGAGE
    assert sc.category == LeadCategory.COLD
    assert eng.state.end_reason == "no_mortgage"


@pytest.mark.parametrize("lang", LANGS)
def test_4_unknown_interest_rate(lang):
    eng, x, sc = run(SCRIPTS["4_unknown_rate"][lang], lang)
    check_guardrails(eng)
    assert x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE
    assert x.interest_rate is None  # unknown stays null
    assert x.mortgage_bank == "Bank Permata"
    assert x.customer_interest in (CustomerInterest.INTERESTED, CustomerInterest.HIGHLY_INTERESTED)
    assert x.follow_up_consent is True


@pytest.mark.parametrize("lang", LANGS)
def test_5_callback_requested(lang):
    eng, x, sc = run(SCRIPTS["5_callback"][lang], lang)
    check_guardrails(eng)
    assert eng.state.end_reason == "callback"
    assert x.callback_requested is True
    assert x.preferred_callback_time is not None
    local = x.preferred_callback_time.astimezone(ZoneInfo("Asia/Jakarta"))
    assert (local.date() - NOW.date()).days == 1 and local.hour == 10
    assert x.call_outcome == CallOutcome.CALLBACK_REQUESTED


def test_6_switches_indonesian_to_english():
    turns = ["Ya betul. Hmm, can we speak English please?", "Yes, I do have a mortgage.", "With BNI.",
             "Three years.", "Seventeen years remaining.", "About 5.5 million a month.", "I don't remember.",
             "Fixed, I think.", "Sounds interesting, why not.", "Yes, that's fine.", "Thursday at 11 am."]
    eng = run_script(turns, customer_name="Kevin", language_mode=LanguageMode.AUTO, now=NOW)
    check_guardrails(eng)
    agent_turns = [t for t in eng.transcript if t.role == "agent"]
    assert detect_language(agent_turns[0].text) == "id"  # opening in Indonesian (default)
    assert all(detect_language(t.text) == "en" for t in agent_turns[1:])  # every reply after the request is English
    x = extract_rules(eng.transcript, reference_time=NOW)
    assert x.language == "en"
    assert x.mortgage_bank == "BNI"
    assert x.monthly_installment == 5_500_000
    assert x.follow_up_consent is True


def test_6b_switches_english_to_indonesian():
    turns = ["Yes, speaking. Bisa pakai bahasa Indonesia saja?", "Iya, masih ada KPR."]
    eng = run_script(turns, customer_name="Sarah", language_mode=LanguageMode.EN, now=NOW)
    agent_turns = [t for t in eng.transcript if t.role == "agent"]
    assert detect_language(agent_turns[0].text) == "en"
    assert detect_language(agent_turns[-1].text) == "id"


@pytest.mark.parametrize("lang", LANGS)
def test_7_asks_for_human(lang):
    eng, x, sc = run(SCRIPTS["7_wants_human"][lang], lang)
    check_guardrails(eng)
    text = agent_text(eng).lower()
    assert ("ai" in text) and ("konsultan" in text or "consultant" in text)
    assert x.wants_human is True
    assert x.follow_up_consent is True
    assert x.preferred_callback_time is not None


@pytest.mark.parametrize("lang", LANGS)
def test_8_asks_for_guaranteed_savings(lang):
    eng, x, sc = run(SCRIPTS["8_guaranteed_savings"][lang], lang)
    check_guardrails(eng)
    text = agent_text(eng).lower()
    assert ("tidak dapat menjamin" in text) or ("can't guarantee" in text) or ("cannot guarantee" in text), text
    assert x.customer_interest in (CustomerInterest.INTERESTED, CustomerInterest.HIGHLY_INTERESTED)


@pytest.mark.parametrize("lang", LANGS)
def test_9_requests_no_further_calls(lang):
    eng, x, sc = run(SCRIPTS["9_do_not_call"][lang], lang)
    check_guardrails(eng)
    assert eng.state.end_reason == "dnc"
    assert x.do_not_contact is True
    assert x.call_outcome == CallOutcome.DO_NOT_CONTACT
    assert sc.category == LeadCategory.COLD
    # The agent must not keep pitching after an opt-out.
    last_agent = [t for t in eng.transcript if t.role == "agent"][-1].text.lower()
    assert "kpr" not in last_agent or "tidak akan" in last_agent or "won't" in last_agent or "will not" in last_agent


@pytest.mark.parametrize("lang", LANGS)
def test_10_incomplete_answers(lang):
    eng, x, sc = run(SCRIPTS["10_incomplete"][lang], lang)
    check_guardrails(eng)
    assert x.mortgage_status == MortgageStatus.UNKNOWN
    assert x.monthly_installment is None and x.interest_rate is None and x.mortgage_bank is None
    assert x.call_outcome == CallOutcome.INCOMPLETE
    assert sc.score == 0


def test_asks_if_ai_is_answered_honestly():
    eng = run_script(["Ini robot ya?"], customer_name="Budi", now=NOW)
    reply = eng.transcript[2].text.lower()
    assert "ai" in reply or "asisten virtual" in reply
