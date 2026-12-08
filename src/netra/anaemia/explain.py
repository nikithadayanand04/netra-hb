"""Offline explanation assistant. It selects approved sentences and never sets care decisions."""

from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer

from . import rules

LANGUAGES = {"en": "English", "kn": "ಕನ್ನಡ", "hi": "हिन्दी"}
LABELS = {
    rules.CLASSES[0]: ("No anaemia on this test", "ಈ ಪರೀಕ್ಷೆಯಲ್ಲಿ ರಕ್ತಹೀನತೆ ಕಂಡಿಲ್ಲ", "इस जाँच में एनीमिया नहीं दिखा"),
    rules.CLASSES[1]: ("Mild anaemia", "ಸೌಮ್ಯ ರಕ್ತಹೀನತೆ", "हल्का एनीमिया"),
    rules.CLASSES[2]: ("Moderate anaemia", "ಮಧ್ಯಮ ರಕ್ತಹೀನತೆ", "मध्यम एनीमिया"),
    rules.CLASSES[3]: ("Severe anaemia", "ತೀವ್ರ ರಕ್ತಹೀನತೆ", "गंभीर एनीमिया"),
    rules.CLASSES[4]: ("Needs review", "ಪರಿಶೀಲನೆ ಬೇಕು", "जाँच की पुष्टि चाहिए"),
    rules.CLASSES[5]: ("Waiting for Hb", "Hb ಫಲಿತಾಂಶ ಬಾಕಿ", "Hb नतीजा बाकी है"),
}
SCRIPT = {
    "normal": (
        "This blood test did not show anaemia for your group. If you feel unwell, tell the health team. Keep your next planned check.",
        "ನಿಮ್ಮ ಗುಂಪಿನ ಮಿತಿಯ ಪ್ರಕಾರ ಈ ರಕ್ತ ಪರೀಕ್ಷೆಯಲ್ಲಿ ರಕ್ತಹೀನತೆ ಕಂಡಿಲ್ಲ. ಅಸ್ವಸ್ಥವಾಗಿದ್ದರೆ ಆರೋಗ್ಯ ತಂಡಕ್ಕೆ ತಿಳಿಸಿ. ಮುಂದಿನ ನಿಗದಿತ ಪರೀಕ್ಷೆಗೆ ಬನ್ನಿ.",
        "आपके समूह की सीमा के अनुसार इस खून की जाँच में एनीमिया नहीं दिखा। तबीयत ठीक न हो तो स्वास्थ्य टीम को बताइए। अगली तय जाँच पर आइए।",
    ),
    "low": (
        "Your Hb is below the level expected for your group. Please speak to the ANM or PHC team to review this result and plan the next visit.",
        "ನಿಮ್ಮ Hb ನಿಮ್ಮ ಗುಂಪಿನ ಮಿತಿಗಿಂತ ಕಡಿಮೆ ಇದೆ. ಈ ಫಲಿತಾಂಶ ಪರಿಶೀಲಿಸಲು ಮತ್ತು ಮುಂದಿನ ಭೇಟಿ ನಿಗದಿಪಡಿಸಲು ಎಎನ್‌ಎಂ ಅಥವಾ ಪ್ರಾಥಮಿಕ ಆರೋಗ್ಯ ಕೇಂದ್ರವನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "आपका Hb आपके समूह की सीमा से कम है। नतीजा दिखाने और अगली मुलाकात तय करने के लिए एएनएम या प्राथमिक स्वास्थ्य केंद्र से बात कीजिए।",
    ),
    "severe": (
        "Your Hb is very low. Please go for urgent clinical assessment at the referral facility. Contact the ANM or local health team now to arrange the referral.",
        "ನಿಮ್ಮ Hb ತುಂಬಾ ಕಡಿಮೆ ಇದೆ. ತುರ್ತು ವೈದ್ಯಕೀಯ ಪರಿಶೀಲನೆಗಾಗಿ ಸೂಚಿಸಿದ ಆಸ್ಪತ್ರೆಗೆ ಹೋಗಿ. ರೆಫರಲ್ ವ್ಯವಸ್ಥೆಗೆ ಈಗಲೇ ಎಎನ್‌ಎಂ ಅಥವಾ ಆರೋಗ್ಯ ತಂಡವನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "आपका Hb बहुत कम है। तुरंत चिकित्सकीय जाँच के लिए रेफरल केंद्र जाइए। रेफरल की व्यवस्था के लिए अभी एएनएम या स्थानीय स्वास्थ्य टीम से संपर्क कीजिए।",
    ),
    "review": (
        "The health team needs to check the measurement or some details before explaining the result. Please take the test slip with you.",
        "ಫಲಿತಾಂಶ ತಿಳಿಸುವ ಮೊದಲು ಆರೋಗ್ಯ ತಂಡವು ಅಳತೆ ಅಥವಾ ಕೆಲವು ವಿವರಗಳನ್ನು ಪರಿಶೀಲಿಸಬೇಕು. ಪರೀಕ್ಷೆಯ ಚೀಟಿಯನ್ನು ತೆಗೆದುಕೊಂಡು ಹೋಗಿ.",
        "नतीजा समझाने से पहले स्वास्थ्य टीम को जाँच या कुछ जानकारी की पुष्टि करनी है। जाँच की पर्ची साथ ले जाइए।",
    ),
    "pending": (
        "We are waiting for a blood Hb result. Once the result is available, we can discuss what it means.",
        "ರಕ್ತದ Hb ಫಲಿತಾಂಶ ಇನ್ನೂ ಬಂದಿಲ್ಲ. ಅದು ಬಂದ ನಂತರ ಅದರ ಅರ್ಥವನ್ನು ತಿಳಿಸುತ್ತೇವೆ.",
        "खून की Hb जाँच का नतीजा अभी बाकी है। नतीजा आने पर हम उसका मतलब समझाएँगे।",
    ),
    "cause": (
        "Hb is a part of blood that carries oxygen. A low Hb result can have several causes. The health team can check the cause.",
        "Hb ರಕ್ತದಲ್ಲಿ ಆಮ್ಲಜನಕವನ್ನು ಸಾಗಿಸುವ ಭಾಗ. ಕಡಿಮೆ Hb ಗೆ ಹಲವು ಕಾರಣಗಳಿರಬಹುದು. ಆರೋಗ್ಯ ತಂಡ ಕಾರಣವನ್ನು ಪರಿಶೀಲಿಸಬಹುದು.",
        "Hb खून का वह हिस्सा है जो ऑक्सीजन पहुँचाता है। कम Hb के कई कारण हो सकते हैं। स्वास्थ्य टीम कारण की जाँच कर सकती है।",
    ),
    "food": (
        "For everyday meals, choose a variety of foods. Dal, beans and dark leafy vegetables provide iron. Include a vitamin C food such as lemon or guava with meals when available.",
        "ಪ್ರತಿದಿನ ವಿವಿಧ ಆಹಾರಗಳನ್ನು ತಿನ್ನಿ. ಬೇಳೆ, ಕಾಳು ಮತ್ತು ಹಸಿರು ಸೊಪ್ಪಿನಲ್ಲಿ ಕಬ್ಬಿಣಾಂಶ ಇದೆ. ಸಾಧ್ಯವಾದರೆ ಊಟದೊಂದಿಗೆ ನಿಂಬೆ ಅಥವಾ ಸೀಬೆಹಣ್ಣಿನಂತಹ ವಿಟಮಿನ್ C ಇರುವ ಆಹಾರ ತೆಗೆದುಕೊಳ್ಳಿ.",
        "रोज़ अलग-अलग तरह का खाना खाइए। दाल, फलियाँ और हरी पत्तेदार सब्ज़ियाँ आयरन देती हैं। उपलब्ध हो तो खाने के साथ नींबू या अमरूद जैसे विटामिन C वाले फल लीजिए।",
    ),
    "medicine": (
        "Ask the health team about any supplement or treatment and follow their instructions. Bring your test slip to the visit.",
        "ಪೂರಕ ಮಾತ್ರೆ ಅಥವಾ ಚಿಕಿತ್ಸೆಯ ಬಗ್ಗೆ ಆರೋಗ್ಯ ತಂಡವನ್ನು ಕೇಳಿ ಮತ್ತು ಅವರ ಸೂಚನೆ ಅನುಸರಿಸಿ. ಪರೀಕ್ಷೆಯ ಚೀಟಿಯನ್ನು ಭೇಟಿಗೆ ತೆಗೆದುಕೊಂಡು ಹೋಗಿ.",
        "किसी भी पूरक या इलाज के लिए स्वास्थ्य टीम से पूछिए और उनके निर्देश मानिए। मुलाकात पर जाँच की पर्ची ले जाइए।",
    ),
    "follow": (
        "Keep the date given by your health worker. Bring your Hb slip and any referral note. If you cannot go on that day, contact your ASHA or ANM.",
        "ಆರೋಗ್ಯ ಕಾರ್ಯಕರ್ತರು ನೀಡಿದ ದಿನಾಂಕವನ್ನು ನೆನಪಿಟ್ಟುಕೊಳ್ಳಿ. Hb ಚೀಟಿ ಮತ್ತು ರೆಫರಲ್ ಚೀಟಿಯನ್ನು ತೆಗೆದುಕೊಂಡು ಹೋಗಿ. ಆ ದಿನ ಹೋಗಲು ಸಾಧ್ಯವಿಲ್ಲದಿದ್ದರೆ ಆಶಾ ಅಥವಾ ಎಎನ್‌ಎಂ ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
        "स्वास्थ्य कार्यकर्ता की दी हुई तारीख याद रखिए। Hb की पर्ची और रेफरल नोट साथ ले जाइए। उस दिन आना संभव न हो तो आशा या एएनएम से संपर्क कीजिए।",
    ),
    "urgent": (
        "If there is severe trouble breathing, chest pain, or fainting, seek emergency care now.",
        "ತೀವ್ರ ಉಸಿರಾಟದ ತೊಂದರೆ, ಎದೆ ನೋವು ಅಥವಾ ಮೂರ್ಛೆ ಇದ್ದರೆ ಈಗಲೇ ತುರ್ತು ವೈದ್ಯಕೀಯ ನೆರವು ಪಡೆಯಿರಿ.",
        "साँस लेने में बहुत तकलीफ़, सीने में दर्द या बेहोशी होने पर अभी आपात चिकित्सा लें।",
    ),
}
EXAMPLES = {
    "result": ("what does my result mean is hb low explain aneamia severity", "ಈ ಫಲಿತಾಂಶದ ಅರ್ಥ ಏನು", "नतीजे का मतलब क्या है"),
    "cause": ("what is haemoglobin hemoglobin why cause anaemia oxygen", "ಹಿಮೋಗ್ಲೋಬಿನ್ ಅಂದರೆ ಏನು ಕಾರಣ", "हीमोग्लोबिन क्या है कारण"),
    "food": ("which food diet eat iron nutrition dal vitamin c", "ಯಾವ ಆಹಾರ ತಿನ್ನಬೇಕು ಕಬ್ಬಿಣ", "क्या खाना खाऊँ आयरन आहार"),
    "medicine": ("tablets iron supplements dose medicine prescription dosage treatment how many", "ಔಷಧಿ ಮಾತ್ರೆ ಚಿಕಿತ್ಸೆ ಎಷ್ಟು", "दवा गोली कितनी इलाज खुराक"),
    "follow": ("when return follow up when next check see again referral visit", "ಮತ್ತೆ ಯಾವಾಗ ಭೇಟಿ ಪರೀಕ್ಷೆ", "दोबारा जाँच कब फॉलो अप रेफरल"),
    "urgent": ("chest pain breathing faint danger emergency urgent breathless", "ಎದೆ ನೋವು ಉಸಿರಾಟ ತುರ್ತು", "सीने में दर्द साँस बेहोशी आपात"),
}


def localized(values, lang):
    return values[("en", "kn", "hi").index(lang)]


def label(classification, lang):
    return localized(LABELS[classification], lang)


def result_script(result, lang):
    grade = result["classification"]
    key = {rules.CLASSES[0]: "normal", "Severe anaemia": "severe", "Needs review": "review", "Pending": "pending"}.get(grade, "low")
    return localized(SCRIPT[key], lang)


@lru_cache(maxsize=1)
def _intent_index():
    topics, phrases = [], []
    for topic, examples in EXAMPLES.items():
        for example in examples:
            topics.append(topic)
            phrases.append(example)
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4))
    return vectorizer, vectorizer.fit_transform(phrases), topics


def answer(question, result, lang):
    vectorizer, index, topics = _intent_index()
    scores = (index @ vectorizer.transform([question[:350]]).T).toarray().ravel()
    best = int(scores.argmax())
    if scores[best] < .10:
        return None, rules.AMB_PROGRAM
    topic = topics[best]
    if topic == "result":
        return (result_script(result, lang), result["source"]) if result else (localized(SCRIPT["cause"], lang), rules.WHO_EDUCATION)
    return localized(SCRIPT[topic], lang), rules.WHO_EDUCATION if topic in ("food", "cause") else rules.AMB_PROGRAM
