"""Result card: one shareable image of a photo screening result, laid out like a lab report slip.

Photo of the measured tissue, the result word, a colour-implied Hb gauge with the age cut-off, severity, the screening
score with its uncertainty band, the photo checks, the date, and a QR code that carries the same summary as text
(needs the optional `segno` package; without it the card is drawn without the QR code)."""
from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent / "static" / "fonts"
W, H = 1000, 620
INK, MUTED, LINE, PAPER = (26, 32, 54), (98, 108, 128), (222, 226, 234), (255, 255, 255)
RED, GREEN, AMBER = (168, 40, 60), (43, 120, 104), (214, 150, 60)
HB_MIN, HB_MAX = 6.0, 15.0


def _font(size: int, bold: bool = False):
    name = "AtkinsonHyperlegible-Bold.ttf" if bold else "AtkinsonHyperlegible-Regular.ttf"
    try:
        return ImageFont.truetype(str(FONTS / name), size)
    except OSError:
        return ImageFont.load_default(size)


def _data_url_image(url: str) -> Image.Image | None:
    try:
        return Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGBA")
    except Exception:
        return None


def _qr(text: str, size: int) -> Image.Image | None:
    try:
        import segno
    except ImportError:
        return None
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="png", scale=8, border=2)
    buf.seek(0)
    return Image.open(buf).convert("RGB").resize((size, size), Image.NEAREST)


def summary_text(info: dict) -> str:
    return (f"NETRA-Hb photo screening | {info['when']} | {info['site']} | {info['age_band']} | "
            f"Result: {info['result']} | Colour-implied Hb ~{info['hb']:.1f} g/dL (cut-off {info['cutoff']:g}) | "
            f"Severity: {info['severity']} | Score {info['p']:.0%} (band {info['band'][0]:.0%}-{info['band'][1]:.0%}) | "
            "Screening only: confirm with a blood Hb test.")


def make_card(res: dict, result_word: str, refer: bool, site_name: str, age_band: str, cutoff: float,
              severity: str, low_confidence: bool) -> tuple[bytes, str]:
    """PNG bytes of the card, and its text summary (the QR content)."""
    when = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M IST")
    hb = float(min(max(res["position"], HB_MIN), HB_MAX))
    info = {"when": when, "site": site_name, "age_band": age_band, "result": result_word, "hb": hb,
            "cutoff": cutoff, "severity": severity, "p": res["p"], "band": res["band"]}
    text = summary_text(info)

    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    accent = RED if refer else GREEN
    d.rectangle([0, 0, W, 86], fill=INK)
    d.text((36, 22), "NETRA-Hb", font=_font(34, True), fill=PAPER)
    d.text((232, 32), "Photo screening result", font=_font(24), fill=(200, 206, 222))
    d.text((W - 36, 34), when, font=_font(20), fill=(200, 206, 222), anchor="ra")

    # photo of the measured tissue
    box = (36, 116, 296, 376)
    d.rounded_rectangle(box, 16, fill=(244, 245, 248), outline=LINE, width=2)
    thumb = _data_url_image(res.get("thumb", ""))
    if thumb is not None:
        thumb.thumbnail((box[2] - box[0] - 24, box[3] - box[1] - 24))
        x = box[0] + (box[2] - box[0] - thumb.width) // 2
        y = box[1] + (box[3] - box[1] - thumb.height) // 2
        img.paste(thumb, (x, y), thumb)
    d.text((166, 392), f"{site_name} · {age_band}", font=_font(19), fill=MUTED, anchor="ma")

    # result word and severity
    x0 = 330
    d.text((x0, 112), "Result", font=_font(20), fill=MUTED)
    d.text((x0, 138), result_word, font=_font(46, True), fill=accent)
    sev = "No anaemia signs" if severity == "none" else f"{severity.capitalize()} pallor signs"
    d.rounded_rectangle([x0, 206, x0 + 260, 244], 19, fill=accent)
    d.text((x0 + 130, 225), sev, font=_font(20, True), fill=PAPER, anchor="mm")
    if low_confidence:
        d.rounded_rectangle([x0 + 274, 206, x0 + 474, 244], 19, outline=AMBER, width=3)
        d.text((x0 + 374, 225), "Low confidence", font=_font(19, True), fill=AMBER, anchor="mm")

    # Hb gauge
    gx0, gx1, gy = x0, W - 40, 310
    d.text((gx0, gy - 60), f"Colour-implied Hb  ~{hb:.1f} g/dL", font=_font(22, True), fill=INK)
    span = gx1 - gx0
    pos = lambda v: gx0 + (min(max(v, HB_MIN), HB_MAX) - HB_MIN) / (HB_MAX - HB_MIN) * span
    d.rounded_rectangle([gx0, gy, pos(cutoff), gy + 22], 11, fill=(240, 196, 200))
    d.rounded_rectangle([pos(cutoff), gy, gx1, gy + 22], 11, fill=(196, 228, 218))
    cx = pos(cutoff)
    d.line([cx, gy - 6, cx, gy + 28], fill=INK, width=3)
    d.text((cx, gy + 34), f"cut-off {cutoff:g}", font=_font(17), fill=INK, anchor="ma")
    for v in range(int(HB_MIN), int(HB_MAX) + 1, 3):
        d.text((pos(v), gy + 58), f"{v}", font=_font(16), fill=MUTED, anchor="ma")
    mx = pos(hb)
    d.polygon([(mx - 12, gy - 16), (mx + 12, gy - 16), (mx, gy + 2)], fill=accent)
    d.ellipse([mx - 9, gy + 2, mx + 9, gy + 20], fill=PAPER, outline=accent, width=4)

    # numbers
    ny = 404
    lo, hi = res["band"]
    cells = [("Screening score", f"{res['p']:.0%}"), ("Similar patients anaemic", f"{lo:.0%} – {hi:.0%}"),
             ("Photo checks", "All passed" if all(c["ok"] for c in res["checks"].values()) else "Retake advised")]
    cw = (W - 40 - x0) // 3
    for i, (k, v) in enumerate(cells):
        cx0 = x0 + i * cw
        d.rounded_rectangle([cx0, ny, cx0 + cw - 12, ny + 84], 12, outline=LINE, width=2)
        d.text((cx0 + 14, ny + 12), k, font=_font(15), fill=MUTED)
        d.text((cx0 + 14, ny + 38), v, font=_font(26, True), fill=INK)

    # footer: advice and QR
    d.line([36, 520, W - 36, 520], fill=LINE, width=2)
    advice = ("Refer for a blood Hb test at the nearest health centre." if refer
              else "No referral from this photo. Re-screen as per the ASHA schedule.")
    d.text((36, 536), advice, font=_font(21, True), fill=INK)
    d.text((36, 568), "Screening only, not a diagnosis. A blood Hb test confirms anaemia.", font=_font(17), fill=MUTED)
    qr = _qr(text, 92)
    if qr is not None:
        img.paste(qr, (W - 36 - 92, 524))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), text
