"""Bilingual plain-language string helpers for English ('en') and Hindi ('hi')."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "blocked_domain": {
        "en": "Blocked navigation to an unlisted domain.",
        "hi": "गैर-सूचीबद्ध डोमेन पर जाना रोक दिया गया।",
    },
    "blocked_injection": {
        "en": "Suspicious instructions inside untrusted content were ignored.",
        "hi": "अविश्वसनीय सामग्री के भीतर संदिग्ध निर्देशों को अनदेखा कर दिया गया।",
    },
    "blocked_sensitive": {
        "en": "Blocked access to a sensitive file without explicit approval.",
        "hi": "बिना स्पष्ट अनुमति के संवेदनशील फ़ाइल तक पहुँच रोक दी गई।",
    },
    "web_undo_notice": {
        "en": "Web submissions cannot be undone automatically.",
        "hi": "वेब सबमिशन अपने-आप वापस नहीं लिए जा सकते।",
    },
    "folder_confirm": {
        "en": "Found a possible renamed folder — please confirm before continuing.",
        "hi": "संभावित बदला हुआ फ़ोल्डर मिला — आगे बढ़ने से पहले पुष्टि करें।",
    },
    "model_offline": {
        "en": "AI provider is offline. Switch provider or use a ready template.",
        "hi": "AI प्रदाता ऑफ़लाइन है। प्रदाता बदलें या तैयार टेम्पलेट इस्तेमाल करें।",
    },
}


def t(key: str, language: str = "en") -> str:
    """Return localized plain-language message in English or Hindi."""
    lang = "hi" if language == "hi" else "en"
    entry = MESSAGES.get(key)
    if entry is None:
        return key
    return entry[lang]


def is_devanagari_present(text: str) -> bool:
    """Return True if text contains Hindi Devanagari Unicode characters."""
    return any("\u0900" <= ch <= "\u097f" for ch in text)
