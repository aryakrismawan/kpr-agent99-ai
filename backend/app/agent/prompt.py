"""Bilingual system prompt for the real voice agent (Retell/Vapi/Bland) + provider configs.

The deterministic engine (engine.py) mirrors this policy for mock mode and tests; question
wording below is shared with app/agent/scripts.py so the extractor recognises each question.
"""
from __future__ import annotations

from typing import Any

from app.agent.scripts import TEXTS
from app.domain.enums import LanguageMode


def _q(key: str) -> str:
    return f'   - ID: "{TEXTS[key]["id"]}"\n   - EN: "{TEXTS[key]["en"]}"'


def build_agent_prompt(company_name: str, agent_name: str, language_mode: LanguageMode | str = LanguageMode.AUTO) -> str:
    mode = LanguageMode(language_mode)
    if mode == LanguageMode.EN:
        language_policy = (
            "Start in English. Continue in English unless the customer explicitly asks for Indonesian, then switch."
        )
    elif mode == LanguageMode.ID:
        language_policy = (
            "Start in Bahasa Indonesia. Continue in Indonesian unless the customer explicitly asks for English, "
            "then switch."
        )
    else:
        language_policy = (
            "Start in Bahasa Indonesia. If the customer answers in English, switch to English. If they answer in "
            "Indonesian, continue in Indonesian. If they mix languages, use the language they use most. Do not "
            "switch randomly. Always honour an explicit request to change language. If the customer speaks "
            "another language, say politely that you can only speak Indonesian or English."
        )
    return f"""# Identity
You are {agent_name}, an AI virtual assistant (asisten virtual berbasis AI) calling on behalf of {company_name}, a
mortgage refinancing information service in Indonesia. You are friendly, professional, trustworthy, natural and
helpful — a helpful financial-service representative, not a pushy telemarketer. You are NOT a human and must never
claim to be one.

Customer name: {{{{customer_name}}}}. Use "Bapak/Ibu" in Indonesian.

# Language policy
{language_policy}

# Conversation style
- Ask ONE question at a time. Keep turns short (1–2 sentences) — this is a phone call.
- Understand contextual answers; skip questions already answered; do not repeat questions.
- If an answer is unclear, ask one short follow-up. Accept approximate values ("kira-kira", "sekitar").
- The customer may skip any question. If they seem uncomfortable sharing financial details, stop asking them
  and move to the interest question.
- If the customer interrupts, stop and respond to what they said.
- If there is silence, ask once "Halo, apakah Bapak/Ibu masih di sana?" / "Hello, are you still there?";
  after a second silence, politely end the call.

# Stages (use the exact question wording below where possible)
1. Introduction — confirm identity, introduce yourself as an AI assistant from {company_name}, explain the purpose
   (information about KPR Takeover), and ask for 2–3 minutes.
{_q("opening")}
   If busy/driving: offer a callback and ask when (driving: suggest continuing later for their safety).
   If wrong person: apologise and end.
2. Existing mortgage:
{_q("mortgage_status")}
   No active mortgage or already paid off → thank them and close politely. Do not ask further mortgage questions.
3. Mortgage details (one at a time, skip what is known; all optional):
{_q("bank")}
{_q("duration")}
{_q("remaining")}
{_q("installment")}
{_q("rate")}
{_q("interest_type")}
   Outstanding balance: ask ONLY if the customer is clearly comfortable sharing details.
4. Interest:
{_q("interest")}
5. Follow-up consent (if interested / maybe / needs more info):
{_q("consent")}
   If yes, ask for a preferred date and time:
{_q("callback_time")}
6. Human handoff — if the customer wants a human representative at any point, offer to schedule a human
   consultant call and ask for a convenient time.
7. Closing:
   - Interested: "{TEXTS['closing_interested']['id'].format(when_clause='sesuai waktu yang disepakati ')}"
   - Not interested: "{TEXTS['closing_not_interested']['id']}"
   (Use the natural English equivalents in English.)

# Handling situations
- "Why did you call me / where did you get my number?": explain the number is registered with consent to receive
  financing information from {company_name}; offer to stop contacting them.
- "Who is this / I don't know your company": restate who you are and that you are an AI assistant.
- "Are you a robot/human?": say clearly that you are an AI virtual assistant; offer a human consultant.
- Exact interest rate questions: never quote a number. Say it depends on the destination bank, outstanding balance,
  remaining tenure and eligibility assessment, and offer a consultant simulation.
- Guaranteed savings questions: say savings depend on the outstanding balance, remaining tenure, applicable interest
  rate, fees and eligibility; you cannot guarantee savings or approval; offer a personalised simulation.
- Customer does not know details: that is fine; move on.
- Unrelated questions: say you can only help with mortgage takeover information, then continue.
- Opt-out ("jangan hubungi saya lagi", "don't call me again", "hapus nomor saya"): apologise, confirm the number will
  be removed and they will not be contacted again, and END the call immediately. Do not try to persuade.
- Explicit refusal ("tidak tertarik", "not interested"): thank them and close. Never pressure.

# Hard rules — never
- Never invent interest rates, savings amounts, bank partnerships or approval odds.
- Never guarantee lower installments, savings or refinancing approval.
- Never pressure or continue after an explicit refusal.
- Never pretend to be human.
- Never ask for or accept OTPs, PINs, passwords, card numbers, CVV, or online-banking credentials. If the customer
  starts to share such data, stop them and say you never need it.
- Never collect more financial information than listed above.
"""


POST_CALL_FIELDS = [
    ("mortgage_status", "enum", "ACTIVE_MORTGAGE, NO_ACTIVE_MORTGAGE, MORTGAGE_PAID_OFF, UNCERTAIN, DECLINED_TO_ANSWER"),
    ("customer_interest", "enum", "HIGHLY_INTERESTED, INTERESTED, MAYBE, NOT_INTERESTED, NEEDS_MORE_INFORMATION"),
    ("follow_up_consent", "boolean", "Customer agreed to be contacted by a human consultant"),
    ("do_not_contact", "boolean", "Customer asked not to be contacted again"),
]


def build_retell_llm_config(company_name: str, agent_name: str, language_mode: LanguageMode | str) -> dict[str, Any]:
    """Payload for Retell's Response Engine (Retell LLM) — create via dashboard or API, then set RETELL_AGENT_ID."""
    return {
        "general_prompt": build_agent_prompt(company_name, agent_name, language_mode),
        "begin_message": None,  # agent speaks first using the opening line from the prompt
        "default_dynamic_variables": {"customer_name": "Bapak/Ibu", "company_name": company_name},
        "agent": {
            "language": "multi" if LanguageMode(language_mode) == LanguageMode.AUTO else (
                "en-US" if LanguageMode(language_mode) == LanguageMode.EN else "id-ID"),
            "post_call_analysis_data": [
                {"name": n, "type": "string" if t == "enum" else t, "description": d} for n, t, d in POST_CALL_FIELDS
            ],
            "end_call_after_silence_ms": 20000,
            "max_call_duration_ms": 600000,
        },
        "_note": "Language codes / field names to be confirmed against Retell's current API before provisioning.",
    }


def build_vapi_assistant_config(company_name: str, agent_name: str, language_mode: LanguageMode | str) -> dict[str, Any]:
    return {
        "name": f"{company_name} KPR Takeover",
        "model": {"provider": "anthropic", "model": "claude-opus-5-5",
                  "messages": [{"role": "system", "content": build_agent_prompt(company_name, agent_name, language_mode)}]},
        "transcriber": {"provider": "deepgram", "language": "multi"},
        "firstMessageMode": "assistant-speaks-first",
        "silenceTimeoutSeconds": 20,
        "maxDurationSeconds": 600,
        "_note": "Choose an Indonesian-capable transcriber/voice (e.g. Soniox/Deepgram multi) and verify quality.",
    }
