"""Illustration images (app/static/guide) and the HTML used to show them. See docs/ui_redesign_plan.md."""

import html

BASE = "/app/static/guide/"

# key: (file, alt text, credit / caption)
IMAGES = {
    "hero": ("hero_blood_test.png", "A gloved hand holding a blood sample tube", "Stock image (rawpixel)."),
    "vessel": ("anaemia_vessel.jpg", "Blood vessel cut-away: many red blood cells when normal, fewer with anaemia",
               "Illustration (AI-modified), @themedicovibes."),
    "eye": ("guide_eye.jpg", "Lower eyelid pulled down: pale inner rim when anaemic, pink when normal", ""),
    "nail": ("guide_nail.jpg", "Nail beds: pale when anaemic, pink when normal", ""),
    "palm": ("guide_palm.jpg", "Open palms: pale when anaemic, pinker when normal", ""),
}
SITE_KEY = {"eye": "eye", "eyelid": "eye", "conjunctiva": "eye", "nail": "nail", "palm": "palm"}


def src(key: str) -> str:
    return BASE + IMAGES[key][0]


def figure(key: str, caption: str = "", cls: str = "", show_credit: bool = True) -> str:
    file, alt, credit = IMAGES[key]
    tag = f'<span class="nh-illus-tag">{html.escape(credit)}</span>' if show_credit and credit else ""
    cap = f"<figcaption>{tag}{caption}</figcaption>" if (caption or tag) else ""
    return (f'<figure class="nh-figure {cls}"><img src="{BASE}{file}" alt="{html.escape(alt)}" loading="lazy">'
            f"{cap}</figure>")


def hero_collage() -> str:
    """Welcome-page hero: the blood-tube image over a glowing ring and a drop shape."""
    return ('<div class="nh-collage">'
            '<span class="nh-collage-drop" aria-hidden="true"></span><span class="nh-collage-ring" aria-hidden="true"></span>'
            f'<div class="nh-tile nh-tile-main"><img src="{src("hero")}" alt="{html.escape(IMAGES["hero"][1])}"></div>'
            '</div>')


VIDEO = "/app/static/video/"


def video_bg(name: str, cls: str) -> str:
    """Muted, looping background clip; decorative only (hidden from screen readers)."""
    return (f'<div class="nh-video {cls}" aria-hidden="true"><video autoplay muted loop playsinline preload="auto" '
            f'disablepictureinpicture><source src="{VIDEO}{name}.mp4" type="video/mp4"></video></div>')


def video_banner(name: str, title: str, text: str) -> str:
    return (f'<section class="nh-video-banner">{video_bg(name, "nh-video-fill")}'
            f'<div class="nh-video-banner-text"><h2>{html.escape(title)}</h2><p>{html.escape(text)}</p></div></section>')
