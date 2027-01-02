"""Multilingual plain-language string helpers for English ('en'), Hindi ('hi'), and Marathi ('mr')."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "blocked_domain": {
        "en": "Blocked navigation to an unlisted domain.",
        "hi": "गैर-सूचीबद्ध डोमेन पर जाना रोक दिया गया।",
        "mr": "सूचीबद्ध नसलेल्या डोमेनवर जाणे थांबवले गेले.",
    },
    "blocked_injection": {
        "en": "Suspicious instructions inside untrusted content were ignored.",
        "hi": "अविश्वसनीय सामग्री के भीतर संदिग्ध निर्देशों को अनदेखा कर दिया गया।",
        "mr": "अविश्वसनीय मजकुरातील संशयास्पद सूचना दुर्लक्षित केल्या गेल्या.",
    },
    "blocked_sensitive": {
        "en": "Blocked access to a sensitive file without explicit approval.",
        "hi": "बिना स्पष्ट अनुमति के संवेदनशील फ़ाइल तक पहुँच रोक दी गई।",
        "mr": "स्पष्ट परवानगीशिवाय संवेदनशील फाइलवरील प्रवेश थांबवला गेला.",
    },
    "web_undo_notice": {
        "en": "Web submissions cannot be undone automatically.",
        "hi": "वेब सबमिशन अपने-आप वापस नहीं लिए जा सकते।",
        "mr": "वेब सबमिशन आपोआप पूर्ववत करता येत नाहीत.",
    },
    "folder_confirm": {
        "en": "Found a possible renamed folder — please confirm before continuing.",
        "hi": "संभावित बदला हुआ फ़ोल्डर मिला — आगे बढ़ने से पहले पुष्टि करें।",
        "mr": "नाव बदललेला संभाव्य फोल्डर सापडला — पुढे जाण्यापूर्वी खात्री करा.",
    },
    "model_offline": {
        "en": "AI provider is offline. Switch provider or use a ready template.",
        "hi": "AI प्रदाता ऑफ़लाइन है। प्रदाता बदलें या तैयार टेम्पलेट इस्तेमाल करें।",
        "mr": "AI प्रदाता ऑफलाइन आहे. प्रदाता बदला किंवा तयार टेम्पलेट वापरा.",
    },
}


def t(key: str, language: str = "en") -> str:
    """Return localized plain-language message in English, Hindi, or Marathi."""
    lang = language if language in {"en", "hi", "mr"} else "en"
    entry = MESSAGES.get(key)
    if entry is None:
        return key
    return entry.get(lang, entry["en"])


def is_devanagari_present(text: str) -> bool:
    """Return True if text contains Devanagari (Hindi/Marathi) Unicode characters."""
    return any("\u0900" <= ch <= "\u097f" for ch in text)
