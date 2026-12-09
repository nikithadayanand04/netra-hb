"""Shared interface components for ASHA workers."""

from dataclasses import dataclass
from html import escape
from io import BytesIO
import json

import pandas as pd
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
import streamlit as st
from pathlib import Path

COLLAGE_CSS = Path(__file__).resolve().parents[1] / "collage.css"

from netra.anaemia import explain, rules

PAGES = {
    "today": (("Today", "ಇಂದು", "आज"),
              ("See your screening work and what needs attention next.", "ಇಂದಿನ ತಪಾಸಣೆ ಮತ್ತು ಬಾಕಿ ಕೆಲಸ ನೋಡಿ.", "आज की जाँच और अगला काम देखें।")),
    "visits": (("House visits", "ಮನೆ ಭೇಟಿಗಳು", "घर की मुलाकातें"),
               ("Log a house even if nobody was tested. That house counts once per day.", "ಯಾರನ್ನೂ ಪರೀಕ್ಷಿಸದಿದ್ದರೂ ಮನೆ ಭೇಟಿಯನ್ನು ದಾಖಲಿಸಿ.", "जाँच न होने पर भी घर की मुलाकात लिखें। एक घर दिन में एक बार गिना जाता है।")),
    "people": (("Beneficiaries", "ಫಲಾನುಭವಿಗಳು", "लाभार्थी"),
               ("Find or add a person before recording an Hb test. Use a household code instead of an address.", "Hb ಪರೀಕ್ಷೆಗೆ ಮೊದಲು ವ್ಯಕ್ತಿಯನ್ನು ಹುಡುಕಿ ಅಥವಾ ಸೇರಿಸಿ.", "Hb जाँच दर्ज करने से पहले व्यक्ति को खोजें या जोड़ें।")),
    "screen": (("Start screening", "ತಪಾಸಣೆ ಆರಂಭಿಸಿ", "जाँच शुरू करें"),
               ("Record a measured blood Hb result. Save a draft if the result is still pending.", "ರಕ್ತದ Hb ಅಳತೆಯನ್ನು ದಾಖಲಿಸಿ. ಫಲಿತಾಂಶ ಬಾಕಿ ಇದ್ದರೆ ಕರಡು ಉಳಿಸಿ.", "खून की जाँच का Hb लिखें। नतीजा बाकी हो तो ड्राफ्ट सहेजें।")),
    "results": (("Results & history", "ಫಲಿತಾಂಶ ಮತ್ತು ಇತಿಹಾಸ", "नतीजे और पुरानी जाँच"),
                ("Open a test to show the result in plain language, find older measurements, or make a patient report.", "ಸರಳ ಫಲಿತಾಂಶ, ಹಿಂದಿನ ಅಳತೆ ಮತ್ತು ವರದಿ ನೋಡಿ.", "सरल नतीजा, पिछली जाँच और रिपोर्ट देखें।")),
    "care": (("Referrals & follow-up", "ರೆಫರಲ್ ಮತ್ತು ಮರುಭೇಟಿ", "रेफरल और अगली मुलाकात"),
             ("See who needs another contact. Record where they were sent and what the health team documented.", "ರೆಫರಲ್ ಮತ್ತು ಮುಂದಿನ ಭೇಟಿಯನ್ನು ದಾಖಲಿಸಿ.", "रेफरल, अगली मुलाकात और स्वास्थ्य टीम की जानकारी लिखें।")),
    "daily": (("Daily tally", "ದಿನದ ಲೆಕ್ಕ", "दिन की गिनती"),
              ("Count houses, people screened, results, referrals and documented treatment decisions for a chosen day.", "ಆಯ್ದ ದಿನದ ಮನೆ, ತಪಾಸಣೆ ಮತ್ತು ರೆಫರಲ್ ಲೆಕ್ಕ ನೋಡಿ.", "चुने दिन के घर, जाँच, नतीजे और रेफरल गिनें।")),
    "analytics": (("Screening analytics", "ತಪಾಸಣೆ ಸಾರಾಂಶ", "जाँच का सार"),
                   ("Compare screening activity and Hb across dates and service areas. Charts use area-level counts.", "ದಿನಾಂಕ ಮತ್ತು ಪ್ರದೇಶದ ತಪಾಸಣೆ ಲೆಕ್ಕ ಹೋಲಿಸಿ.", "तारीख और क्षेत्र के हिसाब से जाँच की गिनती देखें।")),
    "talk": (("Counselling & AI help", "ಸಲಹೆ ಮತ್ತು ಸಹಾಯ", "समझाना और मदद"),
              ("Find simple words to explain anaemia, food, clinic visits and what to say about a saved result.", "ರಕ್ತಹೀನತೆ, ಆಹಾರ ಮತ್ತು ಆರೋಗ್ಯ ಭೇಟಿಯ ಬಗ್ಗೆ ಸರಳ ಸಲಹೆ ನೋಡಿ.", "एनीमिया, खानपान और स्वास्थ्य केंद्र की बात सरल शब्दों में समझाएँ।")),
    "data": (("Data & settings", "ದತ್ತಾಂಶ ಮತ್ತು ಸಂಯೋಜನೆ", "डेटा और सेटिंग"),
              ("Import your screening CSV, review quality, and see which guideline is active.", "CSV ಆಮದು ಮಾಡಿ ಮತ್ತು ಮಾರ್ಗಸೂಚಿ ನೋಡಿ.", "CSV आयात करें, गलतियाँ देखें और लागू नियम जानें।")),
}


@dataclass
class View:
    store: object
    db: object
    actor: object
    lang: str

    @property
    def demo(self):
        return self.store.demo

    @property
    def write(self):
        return not self.demo and self.actor.role != "viewer"

    def t(self, values):
        return explain.localized(values, self.lang)

    def page(self, key):
        return self.t(PAGES[key][0])


def go(page, person=None, screen=None):
    st.session_state["hb_redirect"] = page
    if person is not None:
        st.session_state["hb_preferred_person"] = person
    if screen is not None:
        st.session_state["hb_preferred_screen"] = screen


def mode_for(page="today"):
    mode_changed()
    st.session_state["hb_mode"] = "My records"
    go(page)


def mode_changed():
    for key in ("hb_preferred_person", "hb_preferred_screen", "hb_candidate", "hb_draft", "hb_live_import", "hb_active_form"):
        st.session_state.pop(key, None)


def button(view, page, key=None, **kwargs):
    st.button(view.page(page), key=key or ("jumpto-" + page), on_click=go, args=(page,), **kwargs)


def title(view, page):
    label, why = PAGES[page]
    st.html(f'<section class="asha-heading"><div class="asha-brand">NETRA <span>Hb</span></div>'
            f'<h1>{escape(view.t(label))}</h1><p>{escape(view.t(why))}</p></section>')


def stylesheet():
    st.html("""
    <style>
    :root {--asha-ink:#2B1517;--asha-teal:#2F6B4F;--asha-coral:#B0303B;--asha-pale:#EAF1EC;--asha-line:#EBD9D4;--asha-body:#5A4542}
    @font-face {font-family:"Atkinson Hyperlegible";src:url("/app/static/fonts/AtkinsonHyperlegible-Regular.ttf") format("truetype");font-weight:400;font-display:swap}
    @font-face {font-family:"Atkinson Hyperlegible";src:url("/app/static/fonts/AtkinsonHyperlegible-Bold.ttf") format("truetype");font-weight:700;font-display:swap}
    @font-face {font-family:"Bricolage Grotesque";src:url("/app/static/fonts/BricolageGrotesque-VF.ttf") format("truetype");font-weight:200 800;font-display:swap}
    .stApp {background:#F8EEEB;font-family:"Atkinson Hyperlegible","Noto Sans Kannada","Noto Sans Devanagari",system-ui,sans-serif}
    .stApp h1,.stApp h2,.stApp h3,.asha-heading h1 {font-family:'Iowan Old Style', 'Palatino Linotype', Palatino, Georgia, 'Noto Sans Kannada', 'Noto Sans Devanagari', serif;font-weight:600}
    .stApp .stMainBlockContainer {padding-top:3.1rem;max-width:1180px;}
    .stApp h1,.stApp h2,.stApp h3 {color:var(--asha-ink);letter-spacing:-.018em}
    .stApp [data-testid="stHeadingWithActionElements"] h3 {padding-top:.4rem}
    .asha-brand {font-weight:800;letter-spacing:.11em;color:#8E1B24;font-size:.83rem}
    .asha-brand span {font-weight:600;letter-spacing:0}
    .asha-heading {padding:1.3rem 1.45rem;border:1px solid var(--asha-line);border-radius:20px;background:white;
                  border-top:4px solid var(--asha-coral);margin:0 0 .65rem}
    .asha-heading h1 {margin:.3rem 0 .35rem;padding:0;font-size:clamp(2.1rem,5vw,3.1rem);line-height:1.12}
    .asha-heading p {margin:0;max-width:68ch;color:var(--asha-body);font-size:1.07rem}
    .asha-patient {background:white;border:1px solid var(--asha-line);border-radius:14px;padding:1rem 1.15rem}
    .asha-patient p {font-size:1.2rem;line-height:1.55;margin:.5rem 0;color:var(--asha-ink)}
    .asha-patient strong {font-size:1.45rem;color:var(--asha-teal)}
    .asha-patient.urgent {border-left:5px solid #A8323A}
    .asha-patient.urgent strong {color:#A8323A}
    .stApp [data-testid="stMetric"] {background:#fff;border-radius:16px}
    .stApp button[kind^="primary"] {background:#8E1B24;border-color:#8E1B24;color:white;border-radius:999px}
    .stApp button[kind^="primary"]:hover {background:#6E1219;border-color:#6E1219;color:white}
    .stApp button[kind^="primary"],.stApp button[kind^="secondary"],.stApp [role="radiogroup"] label {min-height:44px}
    .stApp button:focus-visible,.stApp a:focus-visible {outline:2px solid #188977;outline-offset:2px}
    .asha-note {padding:.85rem 1rem;background:var(--asha-pale);border:1px solid #cce2d9;border-radius:9px;color:#134a42}
    @media(max-width:800px) {
      .stApp .stMainBlockContainer {padding-left:.85rem;padding-right:.85rem}
      .st-key-hb_daily_grid [data-testid="stHorizontalBlock"],.st-key-hb_summary_grid [data-testid="stHorizontalBlock"]
        {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));}
      .st-key-hb_daily_grid [data-testid="stColumn"],.st-key-hb_summary_grid [data-testid="stColumn"]
        {width:auto!important;min-width:0!important}
    }
    </style>
    """)
    st.html(f"<style>{COLLAGE_CSS.read_text(encoding='utf-8')}</style>")


def table(items, columns=None, key=None):
    frame = items if isinstance(items, pd.DataFrame) else pd.DataFrame(items)
    if columns and len(frame):
        frame = frame[list(columns)]
    if len(frame):
        st.dataframe(frame, hide_index=True, width="stretch", key=key)
    return frame


def safe_csv(frame):
    def safe(cell):
        return "'" + cell if isinstance(cell, str) and cell.lstrip().startswith(("=", "+", "-", "@")) else cell

    return frame.map(safe).to_csv(index=False).encode("utf-8-sig")


def pdf(title_text, lines):
    out = BytesIO()
    styles = getSampleStyleSheet()
    content = [Paragraph(escape(title_text), styles["Title"]), Spacer(1, 15)]
    for label, value in lines:
        content.append(Paragraph(f"<b>{escape(str(label))}</b> {escape(str(value))}", styles["BodyText"]))
        content.append(Spacer(1, 7))
    SimpleDocTemplate(out, title=title_text).build(content)
    return out.getvalue()


def report_download(view, key, title_text, entries, frame=None, identifier=None):
    if st.button("Prepare downloads", key=key + "-prepare", type="primary"):
        view.store.log_export(key, identifier)
        st.download_button("Download English PDF", pdf(title_text, entries), key + ".pdf",
                           "application/pdf", key=key + "-pdf")
        frame = frame if frame is not None else pd.DataFrame(entries, columns=["Field", "Value"])
        st.download_button("Download CSV", safe_csv(frame), key + ".csv", "text/csv", key=key + "-csv")


def read_aloud(words, view):
    tag = {"en": "en-IN", "kn": "kn-IN", "hi": "hi-IN"}[view.lang]
    button_label = view.t(("Listen", "ಆಲಿಸಿ", "सुनें"))
    unavailable = view.t(("No installed local voice for this language.", "ಈ ಭಾಷೆಯ ಸ್ಥಳೀಯ ಧ್ವನಿ ಲಭ್ಯವಿಲ್ಲ.",
                            "इस भाषा की स्थानीय आवाज़ उपलब्ध नहीं है।"))
    payload = json.dumps([words, tag, unavailable]).replace("<", r"\u003c")
    st.iframe(f"""<button id="play" type="button">{escape(button_label)}</button>
<style>body{{font:16px system-ui,sans-serif;margin:0}}button{{background:#fff;border:1px solid #176c5e;color:#164c42;
border-radius:9px;min-height:42px;padding:0 18px;cursor:pointer;font-size:16px}}#message{{padding-left:8px}}</style>
<span id="message" role="status"></span>
<script>
const [message,tag,unavailable]={payload};
document.getElementById('play').onclick=()=>{{
  const synth=window.speechSynthesis;
  const voice=synth?.getVoices().find(v=>v.localService && v.lang.toLowerCase().split(/[-_]/)[0]===tag.slice(0,2));
  document.getElementById('message').textContent=voice?'':unavailable;
  if (!voice) return;
  const utterance=new SpeechSynthesisUtterance(message);
  utterance.voice=voice;
  utterance.lang=tag;
  utterance.rate=.9;
  synth.cancel();synth.speak(utterance);
}};
</script>""", height=55)


def patient_box(result, view, raw="", unit="", speak=False):
    label = explain.label(result["classification"], view.lang)
    known = f"<p>{escape(str(raw))} {escape(unit)}</p>" if raw else ""
    critical = " urgent" if result["classification"] == "Severe anaemia" else ""
    line = explain.result_script(result, view.lang)
    st.html(f'<section class="asha-patient{critical}"><strong>{escape(label)}</strong>{known}<p>{escape(line)}</p></section>')
    if speak:
        read_aloud(line, view)
    st.caption(view.t(("This is a screening result. The health team checks the cause and decides care.",
                       "ಇದು ತಪಾಸಣೆ ಫಲಿತಾಂಶ. ಕಾರಣ ಮತ್ತು ಚಿಕಿತ್ಸೆಯನ್ನು ಆರೋಗ್ಯ ತಂಡ ನಿರ್ಧರಿಸುತ್ತದೆ.",
                       "यह स्क्रीनिंग का नतीजा है। कारण और देखभाल का फैसला स्वास्थ्य टीम करती है।")))
    st.markdown(f'[Guideline and Hb thresholds]({result["source"]})')
    if result.get("reason"):
        st.caption(result["reason"])


def assistant(view, result=None, prefix="talk"):
    st.caption(view.t(("Ask a question about Hb, food or the next visit. Keep names and phone numbers out of your question.",
                       "Hb, ಆಹಾರ ಅಥವಾ ಮುಂದಿನ ಭೇಟಿಯ ಬಗ್ಗೆ ಕೇಳಿ. ಹೆಸರು ಅಥವಾ ಫೋನ್ ಸಂಖ್ಯೆ ನಮೂದಿಸಬೇಡಿ.",
                       "Hb, खानपान या अगली मुलाकात पर सवाल पूछें। नाम या फ़ोन नंबर न लिखें।")))
    options = ["result", "food", "follow", "medicine"]
    lang_index = ("en", "kn", "hi").index(view.lang)
    examples = {
        "en": ("What does my result mean?", "Which foods provide iron?", "When should I come back?", "Who can advise on medicine?"),
        "kn": ("ಈ ಫಲಿತಾಂಶದ ಅರ್ಥ ಏನು?", "ಯಾವ ಆಹಾರದಲ್ಲಿ ಕಬ್ಬಿಣ ಇದೆ?", "ಮತ್ತೆ ಯಾವಾಗ ಬರಬೇಕು?", "ಔಷಧಿ ಬಗ್ಗೆ ಯಾರನ್ನು ಕೇಳಬೇಕು?"),
        "hi": ("नतीजे का मतलब क्या है?", "किस खाने में आयरन है?", "दोबारा कब आना है?", "दवा के बारे में किससे पूछूँ?"),
    }
    selected = st.selectbox("Quick question", options, index=0, format_func=lambda key: examples[view.lang][options.index(key)],
                            key=prefix + "-quick")
    question = st.text_input("Or type your question", max_chars=250, key=prefix + "-question")
    if st.button("Explain in simple words", key=prefix + "-ask"):
        if question.strip():
            content, source = explain.answer(question, result, view.lang)
        elif selected == "result" and result:
            content, source = explain.result_script(result, view.lang), result["source"]
        elif selected == "result":
            content, source = explain.SCRIPT["cause"][lang_index], rules.WHO_EDUCATION
        else:
            content, source = explain.SCRIPT[selected][lang_index], rules.WHO_EDUCATION if selected == "food" else rules.AMB_PROGRAM
        st.write(content or "Try a question about Hb, food, medicines to discuss with the care team, or a return visit.")
        st.markdown(f"[Source]({source})")
