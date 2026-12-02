"""NLU parsers, rules extraction, LLM-extraction safety net and lead scoring."""
from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.domain.enums import CustomerInterest, InterestType, LeadCategory, MortgageStatus
from app.qualification import nlu
from app.qualification.extractor import extract, extract_llm, extract_rules
from app.qualification.schemas import ExtractionResult
from app.qualification.scoring import ScoringRules, score_lead
from app.voice.base import TranscriptTurn

JKT = ZoneInfo("Asia/Jakarta")
NOW = datetime(2026, 12, 2, 10, 0, tzinfo=JKT)  # Wednesday


# ----------------------------------------------------------------------------- parsers
@pytest.mark.parametrize("text,expected", [
    ("Sekitar 6,5 juta per bulan", 6_500_000),
    ("4.5 juta", 4_500_000),
    ("Rp 3.250.000", 3_250_000),
    ("about 7 million rupiah", 7_000_000),
    ("seven million", 7_000_000),
    ("rahasia", None),
    ("1,2 miliar", 1_200_000_000),
])
def test_parse_money_idr(text, expected):
    assert nlu.parse_money_idr(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("Sekitar 9 persen", 9.0),
    ("8,5%", 8.5),
    ("around 7.25 percent", 7.25),
    ("nggak tahu", None),
    ("90 persen", None),  # implausible rate is rejected
])
def test_parse_rate(text, expected):
    assert nlu.parse_rate(text) == expected


def test_parse_years_relative_and_absolute():
    assert nlu.parse_years("Sudah 4 tahun", 2026) == 4
    assert nlu.parse_years("sejak 2020", 2026) == 6
    assert nlu.parse_years("Masih 11 tahun lagi", None) == 11


@pytest.mark.parametrize("text,bank", [("Di BCA", "BCA"), ("KPR saya di Mandiri", "Bank Mandiri"),
                                       ("with CIMB Niaga", "CIMB Niaga"), ("bank lain", None)])
def test_parse_bank(text, bank):
    assert nlu.parse_bank(text) == bank


@pytest.mark.parametrize("text,status", [
    ("Iya, masih ada KPR", MortgageStatus.ACTIVE_MORTGAGE),
    ("Saya tidak punya KPR", MortgageStatus.NO_ACTIVE_MORTGAGE),
    ("KPR saya sudah lunas", MortgageStatus.MORTGAGE_PAID_OFF),
    ("I don't have a mortgage", MortgageStatus.NO_ACTIVE_MORTGAGE),
])
def test_parse_mortgage_status(text, status):
    assert nlu.parse_mortgage_status(text) == status


def test_parse_callback_time_relative_days_and_hours():
    t = nlu.parse_callback_time("Besok jam 2 siang", NOW, "Asia/Jakarta").astimezone(JKT)
    assert (t.date() - NOW.date()).days == 1 and t.hour == 14
    t = nlu.parse_callback_time("Tomorrow at 3 pm", NOW, "Asia/Jakarta").astimezone(JKT)
    assert (t.date() - NOW.date()).days == 1 and t.hour == 15
    t = nlu.parse_callback_time("Senin jam 4 sore", NOW, "Asia/Jakarta").astimezone(JKT)
    assert t.weekday() == 0 and t.hour == 16 and t > NOW
    assert nlu.parse_callback_time("terserah", NOW, "Asia/Jakarta") is None


@pytest.mark.parametrize("text,lang", [
    ("Iya, masih ada KPR di BCA", "id"),
    ("Yes, I still have a mortgage", "en"),
    ("Can we speak English please?", "en"),
    ("Pakai bahasa Indonesia saja", "id"),
])
def test_detect_language(text, lang):
    assert nlu.detect_language(text) == lang


@pytest.mark.parametrize("text,expected", [
    ("Saya tertarik", CustomerInterest.INTERESTED),
    ("Wah, kalau cicilannya bisa lebih ringan, saya mau", CustomerInterest.HIGHLY_INTERESTED),
    ("Mungkin, tergantung bunganya", CustomerInterest.MAYBE),
    ("Tidak, terima kasih", CustomerInterest.NOT_INTERESTED),
    ("No thanks, I'm not interested", CustomerInterest.NOT_INTERESTED),
    ("Yes, I'm interested, especially if the payment goes down", CustomerInterest.INTERESTED),
    ("Dijamin pasti lebih murah nggak?", None),  # a question back, not a refusal
])
def test_classify_interest(text, expected):
    assert nlu.classify_interest(text) == expected


def test_dnc_intent_detected_in_both_languages():
    assert nlu.detect_intents("Tolong jangan hubungi saya lagi").dnc
    assert nlu.detect_intents("Please don't call me again").dnc
    assert not nlu.detect_intents("Boleh, silakan").dnc


# ----------------------------------------------------------------------------- extraction
def turns(*pairs: tuple[str, str]) -> list[TranscriptTurn]:
    return [TranscriptTurn(role=r, text=t) for r, t in pairs]


def test_rules_extraction_never_invents_values():
    tr = turns(("agent", "Apakah Bapak/Ibu saat ini masih memiliki KPR yang aktif?"),
               ("customer", "Iya masih."),
               ("agent", "Berapa kira-kira cicilan bulanan KPR Bapak/Ibu saat ini?"),
               ("customer", "Wah, rahasia ya."))
    x = extract_rules(tr, reference_time=NOW)
    assert x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE
    assert x.monthly_installment is None
    assert x.interest_rate is None and x.mortgage_bank is None and x.outstanding_balance is None
    assert x.interest_type == InterestType.UNKNOWN
    assert "mortgage_status" in x.evidence and x.evidence["mortgage_status"] == "Iya masih."


def test_rules_extraction_empty_transcript():
    x = extract_rules([], reference_time=NOW)
    assert x.confidence == 0.0
    assert x.mortgage_status == MortgageStatus.UNKNOWN


class FakeLLM:
    def __init__(self, payload: dict | Exception):
        self.payload = payload
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if isinstance(self.payload, Exception):
            raise self.payload
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=json.dumps(self.payload))])


LLM_TRANSCRIPT = turns(("agent", "Apakah Bapak/Ibu masih memiliki KPR yang aktif?"),
                       ("customer", "Masih, di BCA. Cicilan sekitar 6 juta."),
                       ("agent", "Apakah tertarik?"), ("customer", "Tertarik."))


def test_llm_extraction_drops_values_without_transcript_evidence():
    payload = {
        "language": "id", "mortgage_status": "ACTIVE_MORTGAGE", "mortgage_bank": "BCA",
        "monthly_installment": 6_000_000, "interest_rate": 7.5,  # 7.5 is NOT in the transcript
        "customer_interest": "INTERESTED", "summary": "x", "confidence": 0.9,
        "evidence": [{"field": "mortgage_bank", "quote": "di BCA"},
                     {"field": "monthly_installment", "quote": "Cicilan sekitar 6 juta"},
                     {"field": "interest_rate", "quote": "bunga 7,5 persen"}],
    }
    fake = FakeLLM(payload)
    settings = SimpleNamespace(EXTRACTION_MODEL="claude-opus-5-5", ANTHROPIC_API_KEY="x")
    x = extract_llm(LLM_TRANSCRIPT, settings=settings, reference_time=NOW, customer_name="Budi", client=fake)
    assert x.extraction_method == "llm"
    assert x.mortgage_bank == "BCA" and x.monthly_installment == 6_000_000
    assert x.interest_rate is None
    assert any("interest_rate" in e for e in x.extraction_errors)
    sent = fake.calls[0]
    assert sent["model"] == "claude-opus-5-5"
    assert sent["output_config"]["format"]["type"] == "json_schema"


def test_extract_falls_back_to_rules_when_llm_fails(monkeypatch):
    import app.qualification.extractor as ex

    def boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(ex, "extract_llm", boom)
    settings = SimpleNamespace(llm_extraction_enabled=True)
    x = extract(LLM_TRANSCRIPT, settings=settings, reference_time=NOW)
    assert x.extraction_method == "rules"
    assert any(e.startswith("llm_failed") for e in x.extraction_errors)
    assert x.mortgage_status == MortgageStatus.ACTIVE_MORTGAGE


def test_extraction_schema_drops_implausible_values():
    x = ExtractionResult(interest_rate=55.0, remaining_tenure_years=80, monthly_installment=-5)
    assert x.interest_rate is None and x.remaining_tenure_years is None and x.monthly_installment is None


# ----------------------------------------------------------------------------- scoring
def full_hot() -> ExtractionResult:
    return ExtractionResult(mortgage_status=MortgageStatus.ACTIVE_MORTGAGE, mortgage_duration_years=4,
                            remaining_tenure_years=11, interested_in_lower_installments=True,
                            interested_in_lower_interest=True, customer_interest=CustomerInterest.INTERESTED,
                            follow_up_consent=True)


def test_score_all_factors_capped_at_100():
    sc = score_lead(full_hot())
    assert sum(sc.breakdown.values()) == 130
    assert sc.score == 100 and sc.category == LeadCategory.HOT


@pytest.mark.parametrize("fields,score,cat", [
    ({"mortgage_status": MortgageStatus.ACTIVE_MORTGAGE}, 30, LeadCategory.COLD),
    ({"mortgage_status": MortgageStatus.ACTIVE_MORTGAGE, "mortgage_duration_years": 3}, 40, LeadCategory.WARM),
    ({"mortgage_status": MortgageStatus.ACTIVE_MORTGAGE, "mortgage_duration_years": 2}, 30, LeadCategory.COLD),
    ({"mortgage_status": MortgageStatus.ACTIVE_MORTGAGE, "mortgage_duration_years": 3, "remaining_tenure_years": 5,
      "customer_interest": CustomerInterest.INTERESTED}, 70, LeadCategory.HOT),
    ({"customer_interest": CustomerInterest.INTERESTED, "follow_up_consent": True}, 50, LeadCategory.WARM),
    ({}, 0, LeadCategory.COLD),
])
def test_score_thresholds(fields, score, cat):
    sc = score_lead(ExtractionResult(**fields))
    assert (sc.score, sc.category) == (score, cat)


def test_not_interested_and_dnc_are_always_cold():
    x = full_hot()
    x.customer_interest = CustomerInterest.NOT_INTERESTED
    assert score_lead(x).category == LeadCategory.COLD
    y = full_hot()
    y.do_not_contact = True
    assert score_lead(y).category == LeadCategory.COLD


def test_custom_scoring_rules():
    rules = ScoringRules(active_mortgage=50, hot_min=50)
    sc = score_lead(ExtractionResult(mortgage_status=MortgageStatus.ACTIVE_MORTGAGE), rules)
    assert sc.score == 50 and sc.category == LeadCategory.HOT
