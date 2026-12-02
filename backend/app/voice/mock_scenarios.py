"""Scripted customer behaviour for the mock provider. Agent turns are produced by the real
conversation engine, so transcripts reflect the same policy the provider prompt enforces."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.domain.enums import LanguageMode


@dataclass(frozen=True)
class Scenario:
    name: str
    customer_turns: list[str] = field(default_factory=list)
    connect: str = "answered"  # answered | no_answer | busy | failed | voicemail
    recoverable: bool = True
    language_mode: LanguageMode | None = None  # override campaign language (e.g. English-speaking customer)


MOCK_SCENARIOS: dict[str, Scenario] = {
    "highly_interested": Scenario("highly_interested", [
        "Ya, betul saya sendiri. Boleh, silakan.",
        "Iya, masih ada KPR.",
        "Di BCA.",
        "Sudah sekitar 4 tahun.",
        "Masih 11 tahun lagi.",
        "Kira-kira 6,5 juta per bulan.",
        "Kurang tahu persisnya, mungkin sekitar 9 persen.",
        "Sudah floating.",
        "Wah, kalau cicilannya bisa lebih ringan, saya mau.",
        "Boleh, silakan.",
        "Besok jam 2 siang saja.",
    ]),
    "interested": Scenario("interested", [
        "Iya betul. Boleh, sebentar saja ya.",
        "Masih, KPR saya di Mandiri.",
        "Sudah 3 tahun.",
        "Masih sekitar 12 tahun lagi.",
        "Sekitar 4,5 juta sebulan.",
        "Wah kurang tahu.",
        "Masih fixed sampai tahun depan.",
        "Menarik juga, boleh tahu lebih lanjut?",
        "Boleh.",
        "Lusa jam 10 pagi.",
    ]),
    "maybe": Scenario("maybe", [
        "Ya saya sendiri, boleh.",
        "Iya masih ada.",
        "BRI.",
        "Baru 2 tahun.",
        "Masih 18 tahun lagi.",
        "Sekitar 5 juta.",
        "Sekitar 10 persen kalau nggak salah.",
        "Sudah floating.",
        "Mungkin, tergantung bunganya.",
        "Boleh, silakan saja.",
        "Senin jam 4 sore.",
    ]),
    "not_interested": Scenario("not_interested", [
        "Ya, betul. Silakan.",
        "Masih ada.",
        "BTN.",
        "Sudah 6 tahun.",
        "Tinggal 4 tahun lagi.",
        "Rahasia ya.",
        "Tidak mau sebut.",
        "Tidak, terima kasih. Saya sudah nyaman dengan bank saya.",
    ]),
    "no_active_mortgage": Scenario("no_active_mortgage", [
        "Iya betul, ada apa ya?",
        "Oh saya nggak punya KPR, rumah saya beli cash.",
    ]),
    "paid_off": Scenario("paid_off", [
        "Ya saya sendiri. Boleh.",
        "KPR saya sudah lunas tahun lalu.",
    ]),
    "no_answer": Scenario("no_answer", connect="no_answer"),
    "busy": Scenario("busy", connect="busy"),
    "voicemail": Scenario("voicemail", connect="voicemail"),
    "failed_recoverable": Scenario("failed_recoverable", connect="failed", recoverable=True),
    "callback_requested": Scenario("callback_requested", [
        "Aduh, saya lagi rapat nih.",
        "Besok jam 10 pagi saja ya.",
    ]),
    "do_not_contact": Scenario("do_not_contact", [
        "Ya, siapa ini?",
        "Saya tidak tertarik. Tolong jangan hubungi saya lagi dan hapus nomor saya.",
    ]),
    "english_interested": Scenario("english_interested", [
        "Yes, speaking. Sure, go ahead.",
        "Yes, I still have one.",
        "It's with CIMB Niaga.",
        "About five years now.",
        "Around ten years left.",
        "Roughly 7 million rupiah a month.",
        "I think it's around 8.5 percent.",
        "It's already floating.",
        "Yes, I'm interested, especially if the monthly payment can go down.",
        "Sure.",
        "Tomorrow at 3 pm works.",
    ], language_mode=LanguageMode.AUTO),
    "language_switch": Scenario("language_switch", [
        "Ya betul. Hmm, can we speak English please?",
        "Yes, I do have a mortgage.",
        "With BNI.",
        "Three years.",
        "Seventeen years remaining.",
        "About 5.5 million a month.",
        "I don't remember.",
        "Fixed, I think.",
        "Sounds interesting, why not.",
        "Yes, that's fine.",
        "Thursday at 11 am.",
    ]),
    "wants_human": Scenario("wants_human", [
        "Ya betul. Ini robot ya?",
        "Saya lebih nyaman bicara dengan manusia saja.",
        "Besok sore jam 4.",
    ]),
    "asks_guaranteed_savings": Scenario("asks_guaranteed_savings", [
        "Ya betul, boleh.",
        "Masih ada di Bank Danamon.",
        "Sudah 5 tahun.",
        "Masih 10 tahun lagi.",
        "Sekitar 9 juta per bulan.",
        "Nggak tahu.",
        "Floating.",
        "Dijamin pasti lebih murah nggak? Hemat berapa?",
        "Oke, saya tertarik kalau begitu.",
        "Ya, boleh.",
        "Jumat jam 1 siang.",
    ]),
    "unknown_rate": Scenario("unknown_rate", [
        "Iya, silakan.",
        "Ya masih jalan.",
        "Bank Permata.",
        "Kurang ingat, mungkin 3 tahunan.",
        "Nggak tahu juga.",
        "Lupa saya.",
        "Tidak tahu.",
        "Tidak tahu.",
        "Menarik, boleh.",
        "Boleh.",
        "Terserah, kapan saja.",
    ]),
    "incomplete": Scenario("incomplete", [
        "Ya.",
        "Hmm.",
        "",
        "",
    ]),
    "wrong_person": Scenario("wrong_person", ["Maaf, salah sambung. Bukan saya."]),
    "maybe_no_consent": Scenario("maybe_no_consent", [
        "Iya betul, silakan.",
        "Ya, masih ada.",
        "Di OCBC.",
        "Sudah 7 tahun.",
        "Tinggal 8 tahun lagi.",
        "Kira-kira 3 juta per bulan.",
        "Sekitar 7,5 persen.",
        "Masih fixed.",
        "Hmm, mungkin. Saya pikir-pikir dulu.",
        "Nanti saya yang hubungi saja, tidak usah dihubungi dulu.",
    ]),
    "hung_up_midway": Scenario("hung_up_midway", [
        "Ya boleh, sebentar saja.",
        "Masih ada.",
        "Di BNI.",
        "Sudah 5 tahun.",
        "Maaf, sudah dulu ya.",
    ]),
}

# Weighted distribution used when a lead has no explicit scenario (deterministic by phone hash).
DEFAULT_DISTRIBUTION: list[tuple[str, int]] = [
    ("no_answer", 22), ("busy", 6), ("voicemail", 5), ("failed_recoverable", 2),
    ("highly_interested", 10), ("interested", 12), ("maybe", 9), ("not_interested", 12),
    ("no_active_mortgage", 8), ("paid_off", 3), ("callback_requested", 5), ("do_not_contact", 2),
    ("english_interested", 2), ("wants_human", 1), ("asks_guaranteed_savings", 1), ("maybe_no_consent", 6),
    ("hung_up_midway", 3),
]
