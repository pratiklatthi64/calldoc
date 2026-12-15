"""Multilingual templates and helpers for CallDoc AI Receptionist.

Supports English (en-IN), Hindi (hi-IN), Marathi (mr-IN), and Kannada (kn-IN)
in native scripts (Devanagari / Kannada) for natural Sarvam Bulbul TTS output.
"""

from __future__ import annotations

from datetime import datetime
import re

SUPPORTED_LANGUAGES = ("en-IN", "hi-IN", "mr-IN", "kn-IN")

_MONTHS: dict[str, tuple[str, ...]] = {
    "en-IN": (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ),
    "hi-IN": (
        "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
        "जुलाई", "अगस्त", "सितंबर", "अक्तूबर", "नवंबर", "दिसंबर",
    ),
    "mr-IN": (
        "जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून",
        "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर",
    ),
    "kn-IN": (
        "ಜನವರಿ", "ಫೆಬ್ರವರಿ", "ಮಾರ್ಚ್", "ಏಪ್ರಿಲ್", "ಮೇ", "ಜೂನ್",
        "ಜುಲೈ", "ಆಗಸ್ಟ್", "ಸೆಪ್ಟೆಂಬರ್", "ಅಕ್ಟೋಬರ್", "ನವೆಂಬರ್", "ಡಿಸೆಂಬರ್",
    ),
}

_WEEKDAYS: dict[str, tuple[str, ...]] = {
    "en-IN": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "hi-IN": ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"),
    "mr-IN": ("सोमवार", "मंगळवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"),
    "kn-IN": ("ಸೋಮವಾರ", "ಮಂಗಳವಾರ", "ಬುಧವಾರ", "ಗುರುವಾರ", "ಶುಕ್ರವಾರ", "ಶನಿವಾರ", "ಭಾನುವಾರ"),
}

_CONFIRM_YES_LATIN = {
    "yes", "y", "confirm", "confirmed", "sure", "ok", "okay", "please",
    "haan", "ha", "ji", "ho", "hoy", "chalel", "haudu", "sari", "book",
}

_CONFIRM_YES_NATIVE = (
    "हाँ", "हां", "जी", "ठीक", "बिल्कुल",
    "हो", "होय", "चालेल", "नक्की",
    "ಹೌದು", "ಸರಿ", "ಖಂಡಿತ", "ಬುಕ್",
)

_CONFIRM_NO_NATIVE = (
    "नहीं", "नाही", "नको", "रद्द", "ಬೇಡ", "ಇಲ್ಲ",
)


def normalize_language(language_code: str | None) -> str:
    """Map language codes or unknown/auto values to a supported BCP-47 tag."""
    if not language_code:
        return "en-IN"
    cleaned = language_code.strip()
    if cleaned in SUPPORTED_LANGUAGES:
        return cleaned
    lower = cleaned.lower()
    if lower.startswith("hi"):
        return "hi-IN"
    if lower.startswith("mr"):
        return "mr-IN"
    if lower.startswith("kn"):
        return "kn-IN"
    return "en-IN"


def is_affirmative(text: str | None) -> bool:
    """Detect confirmation across English, Hindi, Marathi, and Kannada."""
    raw = (text or "").strip().lower()
    if not raw:
        return False
    for neg in _CONFIRM_NO_NATIVE:
        if neg in raw:
            return False
    if re.search(r"\b(no|nah|nope|cancel|stop|dont|don't)\b", raw):
        return False
    for phrase in _CONFIRM_YES_NATIVE:
        if phrase in raw:
            return True
    tokens = set(re.findall(r"[a-z]+", raw))
    return bool(tokens & _CONFIRM_YES_LATIN)


def format_spoken_date(date_str: str | None, language: str = "en-IN") -> str:
    """Format YYYY-MM-DD cleanly for spoken TTS in the target language."""
    lang = normalize_language(language)
    if not date_str:
        return {
            "hi-IN": "तारीख",
            "mr-IN": "तारीख",
            "kn-IN": "ದಿನಾಂಕ",
        }.get(lang, "that date")
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        weekday = _WEEKDAYS[lang][dt.weekday()]
        month = _MONTHS[lang][dt.month - 1]
        return f"{weekday}, {dt.day} {month}"
    except ValueError:
        return date_str


def greeting_text(language: str = "en-IN") -> str:
    """Opening clinic greeting in the caller's language."""
    lang = normalize_language(language)
    return {
        "en-IN": "Hello, thank you for calling CallDoc Clinic. How can I help with your appointment today?",
        "hi-IN": "नमस्ते, कॉलडॉक क्लिनिक में कॉल करने के लिए धन्यवाद। आज मैं आपके अपॉइंटमेंट में कैसे मदद कर सकती हूँ?",
        "mr-IN": "नमस्कार, कॉलडॉक क्लिनिकमध्ये कॉल केल्याबद्दल धन्यवाद. आज मी तुमच्या अपॉइंटमेंटसाठी कशी मदत करू शकते?",
        "kn-IN": "ನಮಸ್ಕಾರ, ಕಾಲ್‌ಡಾಕ್ ಕ್ಲಿನಿಕ್‌ಗೆ ಕರೆ ಮಾಡಿದ್ದಕ್ಕಾಗಿ ಧನ್ಯವಾದಗಳು. ಇಂದು ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗೆ ನಾನು ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?",
    }[lang]


def summarize_slots_text(
    slots: list[str],
    spoken_date: str,
    user_text: str,
    language: str = "en-IN",
) -> str:
    """Present available slots clearly in a short spoken sentence."""
    lang = normalize_language(language)
    lower = user_text.lower()
    if any(w in lower for w in ("afternoon", "evening", "pm", "शाम", "दुपार", "संध्याकाळ", "ಮಧ್ಯಾಹ್ನ", "ಸಂಜೆ")):
        filtered = [s for s in slots if "PM" in s.upper()]
        if filtered:
            slots = filtered
    elif any(w in lower for w in ("morning", "am", "सुबह", "सकाळ", "ಬೆಳಿಗ್ಗೆ")):
        filtered = [s for s in slots if "AM" in s.upper()]
        if filtered:
            slots = filtered

    if not slots:
        return {
            "en-IN": f"There are no open slots on {spoken_date}. Would you like me to check another date?",
            "hi-IN": f"{spoken_date} को कोई स्लॉट खाली नहीं है। क्या मैं किसी और तारीख को देखूँ?",
            "mr-IN": f"{spoken_date} साठी कोणताही स्लॉट उपलब्ध नाही. मी दुसरी तारीख तपासू का?",
            "kn-IN": f"{spoken_date} ರಂದು ಯಾವುದೇ ಸ್ಲಾಟ್ ಲಭ್ಯವಿಲ್ಲ. ಬೇರೆ ದಿನಾಂಕವನ್ನು ನೋಡಲೇ?",
        }[lang]

    shown = slots[:3]
    joined = ", ".join(shown[:-1]) + f" and {shown[-1]}" if len(shown) > 1 else shown[0]
    if lang == "hi-IN":
        joined_hi = ", ".join(shown)
        return f"{spoken_date} को {joined_hi} के स्लॉट उपलब्ध हैं। आप कौन सा समय चाहेंगे?"
    if lang == "mr-IN":
        joined_mr = ", ".join(shown)
        return f"{spoken_date} साठी {joined_mr} हे स्लॉट उपलब्ध आहेत. तुम्हाला कोणती वेळ हवी आहे?"
    if lang == "kn-IN":
        joined_kn = ", ".join(shown)
        return f"{spoken_date} ರಂದು {joined_kn} ಸಮಯಗಳು ಲಭ್ಯವಿವೆ. ನಿಮಗೆ ಯಾವ ಸಮಯ ಬೇಕು?"

    if lang == "en-IN":
        if len(slots) == 1:
            return f"On {spoken_date}, the available slot is {slots[0]}."
        if len(slots) <= 5:
            return f"On {spoken_date}, Dr. Meera Nair is available at {', '.join(slots)}. Which time would you like me to hold?"
        morning = [s for s in slots if "AM" in s.upper()]
        afternoon = [s for s in slots if "PM" in s.upper()]
        parts: list[str] = []
        if morning:
            parts.append(
                f"morning slots from {morning[0]} to {morning[-1]} (such as {', '.join(morning[:3])})"
            )
        if afternoon:
            parts.append(f"afternoon slots from {afternoon[0]} to {afternoon[-1]}")
        summary = " and ".join(parts)
        return (
            f"On {spoken_date}, we have {len(slots)} open slots — {summary}. "
            "Would morning or afternoon work better for you?"
        )


def collect_missing_text(
    missing_type: str,
    language: str = "en-IN",
    *,
    clarifying: bool = False,
    missing_fields: list[str] | None = None,
) -> str:
    """Ask for a missing field or clarification in the caller's language."""
    lang = normalize_language(language)
    if missing_type == "clarify":
        if lang == "en-IN":
            return (
                "Hello! I am CallDoc's automated AI receptionist for Dr. Meera Nair. "
                "I can check open slots, book, reschedule, or cancel an appointment, "
                "or share clinic hours and policies. How can I assist you today?"
            )
        return {
            "hi-IN": "नमस्ते! मैं डॉ. मीरा नायर की एआई रिसेप्शनिस्ट हूँ। मैं अपॉइंटमेंट बुक करने, बदलने, रद्द करने या क्लिनिक के समय की जानकारी दे सकती हूँ। आज मैं आपकी क्या मदद करूँ?",
            "mr-IN": "नमस्कार! मी डॉ. मीरा नायर यांची एआय रिसेप्शनिस्ट आहे. मी अपॉइंटमेंट बुक करणे, बदलणे, रद्द करणे किंवा क्लिनिकच्या वेळेबद्दल मदत करू शकते. आज मी तुमची कशी मदत करू?",
            "kn-IN": "ನಮಸ್ಕಾರ! ನಾನು ಡಾ. ಮೀರಾ ನಾಯರ್ ಅವರ AI ರಿಸೆಪ್ಷನಿಸ್ಟ್. ನಾನು ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಬುಕ್ ಮಾಡಲು, ಬದಲಾಯಿಸಲು, ರದ್ದುಮಾಡಲು ಅಥವಾ ಕ್ಲಿನಿಕ್ ಮಾಹಿತಿ ನೀಡಲು ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ಇಂದು ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?",
        }[lang]
    if missing_type == "not_confirmed":
        return action_cancelled_text(lang)
    if missing_type == "date":
        return {
            "en-IN": "Which date would you like to check for available appointments?",
            "hi-IN": "आप किस तारीख के लिए उपलब्ध अपॉइंटमेंट देखना चाहेंगे?",
            "mr-IN": "तुम्हाला कोणत्या तारखेचे उपलब्ध अपॉइंटमेंट पाहायचे आहेत?",
            "kn-IN": "ನೀವು ಯಾವ ದಿನಾಂಕದ ಲಭ್ಯವಿರುವ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗಳನ್ನು ನೋಡಲು ಬಯಸುತ್ತೀರಿ?",
        }[lang]
    if missing_type == "name":
        return {
            "en-IN": "May I have your full name for the appointment, please?",
            "hi-IN": "कृपया अपॉइंटमेंट के लिए आपका पूरा नाम बताएं।",
            "mr-IN": "कृपया अपॉइंटमेंटसाठी तुमचे पूर्ण नाव सांगाल का?",
            "kn-IN": "ದಯವಿಟ್ಟು ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗಾಗಿ ನಿಮ್ಮ ಪೂರ್ಣ ಹೆಸರನ್ನು ತಿಳಿಸುತ್ತೀರಾ?",
        }[lang]
    if missing_type == "slot":
        return {
            "en-IN": "What date and time would you prefer for your appointment?",
            "hi-IN": "आप अपने अपॉइंटमेंट के लिए कौन सी तारीख और समय चाहेंगे?",
            "mr-IN": "तुम्हाला तुमच्या अपॉइंटमेंटसाठी कोणती तारीख आणि वेळ हवी आहे?",
            "kn-IN": "ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗೆ ಯಾವ ದಿನಾಂಕ ಮತ್ತು ಸಮಯವನ್ನು ಬಯಸುತ್ತೀರಿ?",
        }[lang]

    field_labels = {
        "hi-IN": {
            "date (YYYY-MM-DD)": "तारीख",
            "full name": "पूरा नाम",
            "phone number": "फ़ोन नंबर",
            "date": "तारीख",
            "time slot": "समय स्लॉट",
            "appointment date": "अपॉइंटमेंट की तारीख",
            "new time slot": "नया समय स्लॉट",
        },
        "mr-IN": {
            "date (YYYY-MM-DD)": "तारीख",
            "full name": "पूर्ण नाव",
            "phone number": "फोन नंबर",
            "date": "तारीख",
            "time slot": "वेळ",
            "appointment date": "अपॉइंटमेंटची तारीख",
            "new time slot": "नवीन वेळ",
        },
        "kn-IN": {
            "date (YYYY-MM-DD)": "ದಿನಾಂಕ",
            "full name": "ಪೂರ್ಣ ಹೆಸರು",
            "phone number": "ಫೋನ್ ಸಂಖ್ಯೆ",
            "date": "ದಿನಾಂಕ",
            "time slot": "ಸಮಯ",
            "appointment date": "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ದಿನಾಂಕ",
            "new time slot": "ಹೊಸ ಸಮಯ",
        },
    }
    if lang == "en-IN":
        joined = ", ".join(missing_fields or []) or "details"
        return f"I'd be happy to help with that. Could you please share your {joined}?"

    labels = [field_labels[lang].get(f, f) for f in (missing_fields or [])]
    joined_native = ", ".join(labels)
    if lang == "hi-IN":
        return f"जी ज़रूर, कृपया अपॉइंटमेंट के लिए अपना {joined_native} बताएं।"
    if lang == "mr-IN":
        return f"हो नक्की, कृपया अपॉइंटमेंटसाठी तुमचे {joined_native} सांगाल का?"
    return f"ಖಂಡಿತ, ದಯವಿಟ್ಟು ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗಾಗಿ ನಿಮ್ಮ {joined_native} ತಿಳಿಸಿ."


def collect_hold_prompt(
    *,
    spoken_date: str,
    slot: str,
    missing_fields: list[str],
    language: str = "en-IN",
) -> str:
    lang = normalize_language(language)
    if lang == "en-IN":
        fields_text = " and ".join(missing_fields)
        return (
            f"I'd be glad to hold {spoken_date} at {slot} with Dr. Meera Nair. "
            f"May I have your {fields_text}?"
        )
    if lang == "hi-IN":
        return f"मैं {spoken_date} को {slot} का स्लॉट रख रही हूँ। कृपया आपका नाम और फ़ोन नंबर बताएं।"
    if lang == "mr-IN":
        return f"मी {spoken_date} रोजी {slot} चा स्लॉट राखून ठेवत आहे. कृपया तुमचे पूर्ण नाव आणि फोन नंबर सांगा."
    return f"ನಾನು {spoken_date} ರಂದು {slot} ಸಮಯವನ್ನು ಕಾಯ್ದಿರಿಸುತ್ತಿದ್ದೇನೆ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಹೆಸರು ಮತ್ತು ಫೋನ್ ಸಂಖ್ಯೆ ತಿಳಿಸಿ."


def confirm_prompt_text(
    *,
    intent: str,
    patient_name: str,
    slot_time: str,
    spoken_date: str,
    language: str = "en-IN",
) -> str:
    """Explicit confirmation prompt before writing an appointment."""
    lang = normalize_language(language)
    if "cancel" in (intent or ""):
        return {
            "en-IN": f"Just to confirm, should I cancel your appointment on {spoken_date}? Please say yes to confirm or no to keep it.",
            "hi-IN": f"पुष्टि करने के लिए, क्या मैं {spoken_date} का आपका अपॉइंटमेंट रद्द कर दूँ? कृपया हाँ या नहीं कहें।",
            "mr-IN": f"खात्री करण्यासाठी, मी {spoken_date} चा तुमचा अपॉइंटमेंट रद्द करू का? कृपया हो किंवा नाही सांगा.",
            "kn-IN": f"ಖಚಿತಪಡಿಸಲು, {spoken_date} ರಂದು ಇರುವ ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಅನ್ನು ರದ್ದುಗೊಳಿಸಲೇ? ದಯವಿಟ್ಟು ಹೌದು ಅಥವಾ ಬೇಡ ಎಂದು ಹೇಳಿ.",
        }[lang]
    if "reschedule" in (intent or ""):
        return {
            "en-IN": f"Just to confirm, should I reschedule your appointment on {spoken_date} to {slot_time}? Please say yes to confirm or no to cancel.",
            "hi-IN": f"पुष्टि करने के लिए, क्या मैं {patient_name} का अपॉइंटमेंट {spoken_date} को {slot_time} पर बदल दूँ?",
            "mr-IN": f"खात्री करण्यासाठी, मी {patient_name} यांची अपॉइंटमेंट {spoken_date} रोजी {slot_time} ला बदलू का?",
            "kn-IN": f"ಖಚಿತಪಡಿಸಲು, {patient_name} ಅವರ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಅನ್ನು {spoken_date} ರಂದು {slot_time} ಕ್ಕೆ ಬದಲಾಯಿಸಲೇ?",
        }[lang]
    return {
        "en-IN": f"Just to confirm, should I book an appointment for {patient_name} on {spoken_date} at {slot_time} with Dr. Meera Nair? Please say yes to confirm or no to change it.",
        "hi-IN": f"पुष्टि करने के लिए, क्या मैं {patient_name} के लिए {spoken_date} को {slot_time} पर अपॉइंटमेंट बुक कर दूँ?",
        "mr-IN": f"खात्री करण्यासाठी, मी {patient_name} यांच्यासाठी {spoken_date} रोजी {slot_time} चा अपॉइंटमेंट बुक करू का?",
        "kn-IN": f"ಖಚಿತಪಡಿಸಲು, {patient_name} ಅವರಿಗಾಗಿ {spoken_date} ರಂದು {slot_time} ಕ್ಕೆ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಬುಕ್ ಮಾಡಲೇ?",
    }[lang]


def action_cancelled_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "Understood, I have not made any changes. Would you like to try a different time or request?",
        "hi-IN": "ठीक है, मैंने कोई बदलाव नहीं किया है। क्या आप कोई दूसरा समय देखना चाहेंगे?",
        "mr-IN": "समजले, मी कोणताही बदल केलेला नाही. तुम्हाला दुसरी वेळ हवी आहे का?",
        "kn-IN": "ಸರಿ, ನಾನು ಯಾವುದೇ ಬದಲಾವಣೆ ಮಾಡಿಲ್ಲ. ನೀವು ಬೇರೆ ಸಮಯವನ್ನು ನೋಡಲು ಬಯಸುತ್ತೀರಾ?",
    }[lang]


def booking_confirmed_text(slot_time: str, spoken_date: str, language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": f"Your appointment is confirmed for {slot_time} on {spoken_date}. Please arrive ten minutes early. Is there anything else I can help with?",
        "hi-IN": f"आपका अपॉइंटमेंट {spoken_date} को {slot_time} के लिए बुक और पक्का हो गया है। कृपया दस मिनट पहले पहुंचें।",
        "mr-IN": f"तुमचा अपॉइंटमेंट {spoken_date} रोजी {slot_time} साठी बुक झाला आहे. कृपया दहा मिनिटे आधी या.",
        "kn-IN": f"ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ {spoken_date} ರಂದು {slot_time} ಕ್ಕೆ ಖಚಿತವಾಗಿದೆ. ದಯವಿಟ್ಟು ಹತ್ತು ನಿಮಿಷ ಮುಂಚಿತವಾಗಿ ಬನ್ನಿ.",
    }[lang]


def reschedule_confirmed_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "Your appointment has been successfully rescheduled. Is there anything else I can help you with?",
        "hi-IN": "आपका अपॉइंटमेंट सफलतापूर्वक बदल दिया गया है। क्या मैं आपकी और कोई मदद कर सकती हूँ?",
        "mr-IN": "तुमचा अपॉइंटमेंट यशस्वीरित्या बदलला आहे. आणखी काही मदत हवी आहे का?",
        "kn-IN": "ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಅನ್ನು ಯಶಸ್ವಿಯಾಗಿ ಬದಲಾಯಿಸಲಾಗಿದೆ. ಬೇರೆ ಏನಾದರೂ ಸಹಾಯ ಬೇಕೇ?",
    }[lang]


def cancel_confirmed_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "Your appointment has been cancelled. Let me know whenever you would like to book again.",
        "hi-IN": "आपका अपॉइंटमेंट रद्द कर दिया गया है। जब भी आप नया अपॉइंटमेंट चाहें, बताएं।",
        "mr-IN": "तुमचा अपॉइंटमेंट रद्द केला आहे. जेव्हा पुन्हा बुक करायचा असेल तेव्हा सांगा.",
        "kn-IN": "ನಿಮ್ಮ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ರದ್ದುಗೊಳಿಸಲಾಗಿದೆ. ನೀವು ಮತ್ತೆ ಬುಕ್ ಮಾಡಲು ಬಯಸಿದಾಗ ತಿಳಿಸಿ.",
    }[lang]


def slot_conflict_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "That slot was just taken. Would you like me to check another available time?",
        "hi-IN": "वह स्लॉट अभी बुक हो गया है। क्या मैं कोई दूसरा उपलब्ध समय देखूँ?",
        "mr-IN": "तो स्लॉट आत्ताच बुक झाला आहे. मी दुसरी उपलब्ध वेळ तपासू का?",
        "kn-IN": "ಆ ಸಮಯ ಈಗಾಗಲೇ ಬುಕ್ ಆಗಿದೆ. ಬೇರೆ ಲಭ್ಯವಿರುವ ಸಮಯವನ್ನು ನೋಡಲೇ?",
    }[lang]


def staff_handoff_text(reason: str, language: str = "en-IN") -> str:
    lang = normalize_language(language)
    if reason == "emergency":
        return {
            "en-IN": "This sounds like a medical emergency. Please hang up and call emergency services on 112 or 108 immediately, or visit your nearest emergency room. I am also alerting our clinic staff now.",
            "hi-IN": "यह मेडिकल इमरजेंसी लग रही है। कृपया तुरंत 112 या 108 पर आपातकालीन सेवा को कॉल करें या नजदीकी अस्पताल जाएं। मैं क्लिनिक स्टाफ को भी सूचित कर रही हूँ।",
            "mr-IN": "ही वैद्यकीय आणीबाणी वाटत आहे. कृपया ताबडतोब 112 किंवा 108 वर संपर्क साधा किंवा जवळच्या इमर्जन्सी विभागात जा. मी क्लिनिक स्टाफलाही कळवत आहे.",
            "kn-IN": "ಇದು ವೈದ್ಯಕೀಯ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಂತೆ ಕಾಣುತ್ತಿದೆ. ದಯವಿಟ್ಟು ತಕ್ಷಣ 112 ಅಥವಾ 108 ಕ್ಕೆ ಕರೆ ಮಾಡಿ ಅಥವಾ ಹತ್ತಿರದ ತುರ್ತು ಚಿಕಿತ್ಸಾ ಘಟಕಕ್ಕೆ ಭೇಟಿ ನೀಡಿ. ನಾನು ಕ್ಲಿನಿಕ್ ಸಿಬ್ಬಂದಿಗೂ ತಿಳಿಸುತ್ತಿದ್ದೇನೆ.",
        }[lang]
    if reason == "medical_advice":
        return {
            "en-IN": "I am an AI scheduling assistant and cannot give medical advice or diagnose symptoms. Let me connect you with our clinic staff so a clinician can help you.",
            "hi-IN": "मैं केवल अपॉइंटमेंट सहायता के लिए हूँ और चिकित्सकीय सलाह नहीं दे सकती। मैं आपको क्लिनिक स्टाफ से जोड़ रही हूँ।",
            "mr-IN": "मी अपॉइंटमेंट सहाय्यक आहे आणि वैद्यकीय सल्ला देऊ शकत नाही. मी तुम्हाला आमच्या क्लिनिक स्टाफशी जोडत आहे.",
            "kn-IN": "ನಾನು ಕೇವಲ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಸಹಾಯಕಿಯಾಗಿದ್ದು ವೈದ್ಯಕೀಯ ಸಲಹೆ ನೀಡಲು ಸಾಧ್ಯವಿಲ್ಲ. ನಾನು ನಿಮ್ಮನ್ನು ಕ್ಲಿನಿಕ್ ಸಿಬ್ಬಂದಿಗೆ ಸಂಪರ್ಕಿಸುತ್ತಿದ್ದೇನೆ.",
        }[lang]
    if reason == "prompt_injection":
        return {
            "en-IN": "I can only help with clinic appointment scheduling and general clinic information. How can I assist with your visit today?",
            "hi-IN": "मैं केवल क्लिनिक अपॉइंटमेंट और सामान्य जानकारी में ही मदद कर सकती हूँ। आज मैं आपकी क्या सहायता करूँ?",
            "mr-IN": "मी फक्त क्लिनिक अपॉइंटमेंट आणि सामान्य माहितीसाठीच मदत करू शकते. आज मी तुमची कशी मदत करू?",
            "kn-IN": "ನಾನು ಕ್ಲಿನಿಕ್ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಮತ್ತು ಸಾಮಾನ್ಯ ಮಾಹಿತಿಗೆ ಮಾತ್ರ ಸಹಾಯ ಮಾಡಬಲ್ಲೆ. ಇಂದು ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?",
        }[lang]
    return {
        "en-IN": "Let me connect you with our clinic staff so they can assist you directly.",
        "hi-IN": "मैं आपको हमारे क्लिनिक के फ्रंट-डेस्क स्टाफ से जोड़ रही हूँ ताकि वे आपकी सीधे मदद कर सकें।",
        "mr-IN": "मी तुम्हाला आमच्या क्लिनिकच्या फ्रंट-डेस्क टीमशी जोडत आहे जेणेकरून ते तुम्हाला थेट मदत करू शकतील.",
        "kn-IN": "ನಾನು ನಿಮ್ಮನ್ನು ನಮ್ಮ ಕ್ಲಿನಿಕ್ ಫ್ರಂಟ್-ಡೆಸ್ಕ್ ಸಿಬ್ಬಂದಿಗೆ ಸಂಪರ್ಕಿಸುತ್ತಿದ್ದೇನೆ.",
    }[lang]


def fallback_error_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "I am having trouble accessing the clinic schedule right now. Let me connect you with our clinic staff.",
        "hi-IN": "मुझे अभी क्लिनिक शेड्यूल देखने में समस्या हो रही है। मैं आपको क्लिनिक स्टाफ से जोड़ रही हूँ।",
        "mr-IN": "मला सध्या क्लिनिकचे वेळापत्रक पाहण्यात अडचण येत आहे. मी तुम्हाला क्लिनिक स्टाफशी जोडत आहे.",
        "kn-IN": "ಕ್ಲಿನಿಕ್ ವೇಳಾಪಟ್ಟಿಯನ್ನು ಪಡೆಯಲು ನನಗೆ ಈಗ ತೊಂದರೆಯಾಗುತ್ತಿದೆ. ನಾನು ನಿಮ್ಮನ್ನು ಕ್ಲಿನಿಕ್ ಸಿಬ್ಬಂದಿಗೆ ಸಂಪರ್ಕಿಸುತ್ತಿದ್ದೇನೆ.",
    }[lang]


def unclear_speech_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "Sorry, I did not catch that clearly. Could you please repeat that once more?",
        "hi-IN": "माफ़ कीजिए, मुझे स्पष्ट सुनाई नहीं दिया। कृपया एक बार फिर कहें।",
        "mr-IN": "माफ करा, मला नीट ऐकू आले नाही. कृपया पुन्हा एकदा सांगाल का?",
        "kn-IN": "ಕ್ಷಮಿಸಿ, ನನಗೆ ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಹೇಳುತ್ತೀರಾ?",
    }[lang]


def trouble_hearing_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "I am having trouble hearing clearly. Let me connect you with our clinic staff right away.",
        "hi-IN": "मुझे स्पष्ट सुनने में समस्या हो रही है। मैं आपको अभी हमारे क्लिनिक स्टाफ से जोड़ रही हूँ।",
        "mr-IN": "मला नीट ऐकण्यात अडचण येत आहे. मी तुम्हाला लगेच आमच्या क्लिनिक स्टाफशी जोडत आहे.",
        "kn-IN": "ನನಗೆ ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಿಕೊಳ್ಳಲು ತೊಂದರೆಯಾಗುತ್ತಿದೆ. ನಾನು ನಿಮ್ಮನ್ನು ತಕ್ಷಣ ಕ್ಲಿನಿಕ್ ಸಿಬ್ಬಂದಿಗೆ ಸಂಪರ್ಕಿಸುತ್ತಿದ್ದೇನೆ.",
    }[lang]


def timeout_error_text(language: str = "en-IN") -> str:
    lang = normalize_language(language)
    return {
        "en-IN": "Our voice service is taking too long right now. Please try again or speak with our clinic staff.",
        "hi-IN": "अभी हमारी वॉइस सेवा में थोड़ा समय लग रहा है। कृपया फिर से प्रयास करें या क्लिनिक स्टाफ से बात करें।",
        "mr-IN": "सध्या आमच्या व्हॉइस सेवेला थोडा वेळ लागत आहे. कृपया पुन्हा प्रयत्न करा किंवा क्लिनिक स्टाफशी बोला.",
        "kn-IN": "ನಮ್ಮ ವಾಯ್ಸ್ ಸೇವೆಗೆ ಈಗ ಸ್ವಲ್ಪ ಸಮಯ ತೆಗೆದುಕೊಳ್ಳುತ್ತಿದೆ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ ಅಥವಾ ಕ್ಲಿನಿಕ್ ಸಿಬ್ಬಂದಿಯೊಂದಿಗೆ ಮಾತನಾಡಿ.",
    }[lang]
