"""Canonical bilingual agent utterances. Used by the deterministic engine (mock calls, tests) and
quoted in the provider system prompt so real agents ask the same questions the extractor expects."""
from __future__ import annotations

TEXTS: dict[str, dict[str, str]] = {
    "opening": {
        "id": (
            "Halo, selamat {greeting}. Apakah saya sedang berbicara dengan Bapak/Ibu {name}? "
            "Perkenalkan, saya {agent}, asisten virtual berbasis AI dari {company}. Saya menghubungi Bapak/Ibu "
            "untuk memberikan informasi mengenai program Takeover KPR, yaitu opsi pemindahan KPR ke bank lain "
            "yang mungkin menawarkan suku bunga atau cicilan yang lebih kompetitif. "
            "Apakah Bapak/Ibu berkenan meluangkan waktu sekitar 2–3 menit?"
        ),
        "en": (
            "Hello, good {greeting}. Am I speaking with {name}? My name is {agent}, and I'm an AI assistant "
            "from {company}. I'm calling to share some information about mortgage refinancing, also known as a "
            "mortgage takeover, which may offer more competitive interest rates or monthly installments. "
            "Would you have two or three minutes to talk?"
        ),
    },
    "ack": {"id": "Baik, terima kasih.", "en": "Great, thank you."},
    "ack_unknown": {"id": "Tidak apa-apa, perkiraan saja sudah cukup.", "en": "That's completely fine."},
    "ack_skip": {"id": "Baik, tidak apa-apa, kita lewati saja.", "en": "No problem, we can skip that."},
    "mortgage_status": {
        "id": "Apakah saat ini Bapak/Ibu masih memiliki KPR yang sedang berjalan?",
        "en": "Do you currently have an active mortgage?",
    },
    "mortgage_clarify": {
        "id": "Maksud saya, apakah saat ini Bapak/Ibu masih membayar cicilan rumah ke bank?",
        "en": "I mean, are you still paying a home loan to a bank at the moment?",
    },
    "bank": {"id": "Saat ini KPR Bapak/Ibu berada di bank mana?", "en": "Which bank is your mortgage currently with?"},
    "duration": {
        "id": "KPR tersebut sudah berjalan berapa lama?",
        "en": "How long has the mortgage been running so far?",
    },
    "remaining": {
        "id": "Kira-kira masih berapa lama lagi masa cicilan KPR-nya?",
        "en": "Roughly how much longer is left on the mortgage term?",
    },
    "installment": {
        "id": "Untuk cicilan per bulan saat ini, kira-kira berada di kisaran berapa?",
        "en": "What is your current monthly installment, roughly?",
    },
    "rate": {
        "id": "Apakah Bapak/Ibu mengetahui suku bunga KPR yang sedang berlaku saat ini?",
        "en": "Do you happen to know the current interest rate on your mortgage?",
    },
    "interest_type": {
        "id": "Apakah saat ini masih dalam masa bunga fixed atau sudah masuk floating?",
        "en": "Is it still in the fixed-rate period, or has it moved to floating?",
    },
    "interest": {
        "id": (
            "Jika ada kesempatan untuk memindahkan KPR ke bank lain dengan penawaran suku bunga yang lebih "
            "kompetitif dan potensi cicilan bulanan yang lebih ringan, apakah Bapak/Ibu tertarik untuk "
            "mempertimbangkannya?"
        ),
        "en": (
            "If there were an opportunity to transfer your mortgage to another bank with a potentially more "
            "competitive interest rate and lower monthly installments, would you be interested in exploring "
            "that option?"
        ),
    },
    "maybe_explain": {
        "id": (
            "Tentu, keputusannya sepenuhnya di tangan Bapak/Ibu. Konsultan kami bisa membuatkan simulasi gratis "
            "berdasarkan kondisi KPR Bapak/Ibu, tanpa kewajiban apa pun."
        ),
        "en": (
            "Of course, the decision is entirely yours. Our consultant can prepare a free simulation based on "
            "your mortgage, with no obligation."
        ),
    },
    "consent": {
        "id": (
            "Apakah Bapak/Ibu bersedia dihubungi oleh konsultan kami untuk mendapatkan informasi dan simulasi "
            "Takeover KPR lebih lanjut?"
        ),
        "en": (
            "Would you be willing to be contacted by one of our consultants for more details and a personalized "
            "takeover simulation?"
        ),
    },
    "callback_time": {
        "id": "Kapan waktu yang paling nyaman bagi Bapak/Ibu untuk dihubungi konsultan kami? Misalnya besok jam 10 pagi.",
        "en": "When would be a convenient time for our consultant to call you? For example, tomorrow at 10 am.",
    },
    "busy_callback": {
        "id": "Baik, mohon maaf mengganggu. Kapan waktu yang tepat untuk kami hubungi kembali?",
        "en": "No problem, sorry for the interruption. When would be a better time for us to call you back?",
    },
    "driving_callback": {
        "id": "Demi keselamatan Bapak/Ibu, sebaiknya kita lanjutkan nanti saja. Kapan waktu yang tepat untuk kami hubungi kembali?",
        "en": "For your safety, let's continue another time. When would be a good time to call you back?",
    },
    "callback_confirm": {
        "id": "Baik, kami akan menghubungi Bapak/Ibu kembali pada {when}. Terima kasih atas waktunya, selamat beraktivitas.",
        "en": "Alright, we'll call you back on {when}. Thank you for your time, have a nice day.",
    },
    "callback_unspecified": {
        "id": "Baik, kami akan menghubungi Bapak/Ibu kembali di lain waktu. Terima kasih, selamat beraktivitas.",
        "en": "Alright, we'll try you again another time. Thank you, have a nice day.",
    },
    "closing_interested": {
        "id": (
            "Terima kasih atas waktunya, Bapak/Ibu. Informasi awal sudah kami catat. Tim konsultan kami akan "
            "menghubungi Bapak/Ibu {when_clause}untuk menjelaskan lebih lanjut mengenai opsi Takeover KPR."
        ),
        "en": (
            "Thank you for your time. I've noted the initial information. Our consultant team will contact you "
            "{when_clause}to explain the mortgage takeover options in more detail."
        ),
    },
    "closing_not_interested": {
        "id": "Baik, tidak masalah. Terima kasih atas waktunya, Bapak/Ibu. Semoga hari Bapak/Ibu menyenangkan.",
        "en": "Alright, no problem at all. Thank you for your time, and have a pleasant day.",
    },
    "closing_no_consent": {
        "id": (
            "Baik, tidak masalah. Jika suatu saat Bapak/Ibu ingin informasi lebih lanjut, Bapak/Ibu bisa "
            "menghubungi {company}. Terima kasih atas waktunya, semoga hari Bapak/Ibu menyenangkan."
        ),
        "en": (
            "No problem. If you'd like more information later, feel free to contact {company}. Thank you for "
            "your time, and have a pleasant day."
        ),
    },
    "closing_no_mortgage": {
        "id": (
            "Baik, terima kasih atas informasinya. Program ini khusus untuk KPR yang sedang berjalan, jadi saya "
            "tidak akan mengganggu waktu Bapak/Ibu lebih lama. Semoga hari Bapak/Ibu menyenangkan."
        ),
        "en": (
            "I see, thank you for letting me know. This program is only for active mortgages, so I won't take "
            "more of your time. Have a pleasant day."
        ),
    },
    "closing_declined_talk": {
        "id": "Baik, mohon maaf telah mengganggu. Terima kasih, semoga hari Bapak/Ibu menyenangkan.",
        "en": "Alright, sorry to have bothered you. Thank you, and have a nice day.",
    },
    "closing_wrong_person": {
        "id": "Mohon maaf atas ketidaknyamanannya. Kami akan memperbarui data kami. Terima kasih, selamat beraktivitas.",
        "en": "I apologize for the inconvenience. We'll update our records. Thank you, and have a good day.",
    },
    "closing_dnc": {
        "id": (
            "Baik, kami mohon maaf atas ketidaknyamanannya. Nomor Bapak/Ibu akan segera kami hapus dari daftar "
            "panggilan kami dan tidak akan dihubungi lagi. Terima kasih, selamat beraktivitas."
        ),
        "en": (
            "Understood, and I'm sorry for the inconvenience. Your number will be removed from our calling list "
            "right away and you won't be contacted again. Thank you, goodbye."
        ),
    },
    "closing_silence": {
        "id": "Sepertinya sambungannya kurang jelas. Kami akan mencoba menghubungi kembali di lain waktu. Terima kasih.",
        "en": "It seems the line isn't clear. We'll try to reach you another time. Thank you.",
    },
    "silence_prompt": {"id": "Halo, apakah Bapak/Ibu masih di sana?", "en": "Hello, are you still there?"},
    "is_ai": {
        "id": (
            "Betul, saya adalah asisten virtual berbasis AI, bukan manusia. Jika Bapak/Ibu lebih nyaman, "
            "konsultan manusia kami juga bisa menghubungi Bapak/Ibu."
        ),
        "en": (
            "Yes, I'm an AI virtual assistant, not a human. If you prefer, one of our human consultants can "
            "also call you."
        ),
    },
    "why_contacted": {
        "id": (
            "Kami menghubungi Bapak/Ibu karena nomor ini terdaftar dengan persetujuan untuk menerima informasi "
            "produk pembiayaan dari {company}. Jika Bapak/Ibu tidak ingin dihubungi lagi, cukup sampaikan saja."
        ),
        "en": (
            "We're calling because this number is registered with consent to receive financing information from "
            "{company}. If you'd prefer not to be contacted again, just let me know."
        ),
    },
    "who": {
        "id": "Saya {agent}, asisten virtual AI dari {company}, layanan informasi Takeover KPR.",
        "en": "I'm {agent}, an AI virtual assistant from {company}, a mortgage takeover information service.",
    },
    "rate_question": {
        "id": (
            "Untuk suku bunga pastinya, saya tidak dapat menyebutkan angka karena tergantung bank tujuan, sisa "
            "pokok pinjaman, tenor, dan hasil penilaian kelayakan. Konsultan kami bisa memberikan simulasi yang "
            "sesuai dengan kondisi Bapak/Ibu."
        ),
        "en": (
            "I can't quote an exact rate, because it depends on the destination bank, your outstanding balance, "
            "the remaining tenure, and an eligibility assessment. Our consultant can prepare a simulation for "
            "your situation."
        ),
    },
    "guarantee": {
        "id": (
            "Kami tidak dapat menjamin penghematan atau persetujuan, karena hasilnya tergantung pada sisa pokok "
            "pinjaman, sisa tenor, suku bunga yang berlaku, biaya-biaya, dan kelayakan dari bank. Konsultan kami "
            "bisa membuatkan simulasi personal agar Bapak/Ibu bisa menilai sendiri."
        ),
        "en": (
            "We can't guarantee savings or approval, because it depends on your outstanding balance, remaining "
            "tenure, applicable interest rate, fees, and the bank's eligibility assessment. Our consultant can "
            "prepare a personalized simulation so you can judge for yourself."
        ),
    },
    "human_handoff": {
        "id": "Tentu, saya bisa menjadwalkan konsultan manusia kami untuk menghubungi Bapak/Ibu.",
        "en": "Of course, I can arrange for one of our human consultants to call you.",
    },
    "off_topic": {
        "id": "Mohon maaf, saya hanya dapat membantu terkait informasi Takeover KPR.",
        "en": "I'm sorry, I can only help with information about mortgage takeovers.",
    },
    "repeat": {"id": "Mohon maaf, boleh diulangi?", "en": "Sorry, could you say that again?"},
    "language_switch_en": {"en": "Sure, we can continue in English."},
    "language_switch_id": {"id": "Baik, kita lanjutkan dalam Bahasa Indonesia."},
    "other_language": {
        "id": "Mohon maaf, saat ini saya hanya dapat berbicara dalam Bahasa Indonesia atau Bahasa Inggris.",
        "en": "I'm sorry, I can only speak Indonesian or English at the moment.",
    },
}


def t(key: str, lang: str, **kwargs: str) -> str:
    variants = TEXTS[key]
    text = variants.get(lang) or next(iter(variants.values()))
    return text.format(**kwargs) if kwargs else text


def greeting_for_hour(hour: int, lang: str) -> str:
    if lang == "en":
        return "morning" if hour < 12 else ("afternoon" if hour < 18 else "evening")
    if hour < 11:
        return "pagi"
    if hour < 15:
        return "siang"
    if hour < 18:
        return "sore"
    return "malam"


def format_when(dt, lang: str) -> str:  # dt: aware datetime in local tz
    days_id = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    months_id = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
                 "Oktober", "November", "Desember"]
    if lang == "en":
        return dt.strftime("%A, %d %B at %H:%M")
    return f"{days_id[dt.weekday()]}, {dt.day} {months_id[dt.month - 1]} pukul {dt.strftime('%H.%M')}"
