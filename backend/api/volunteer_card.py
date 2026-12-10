"""Render the approved volunteer card from HBPL's supplied HTML design."""
import base64
import html
from pathlib import Path

from weasyprint import HTML


TEMPLATE = Path(__file__).resolve().parent / "templates" / "volunteer_id_card.html"


def render_volunteer_card(application, website):
    markup = TEMPLATE.read_text(encoding="utf-8")
    with application.photo.open("rb") as photo:
        photo_data = base64.b64encode(photo.read()).decode("ascii")
    extension = Path(application.photo.name).suffix.lower()
    media_type = "image/png" if extension == ".png" else "image/jpeg"
    portrait = f'<img class="photo" src="data:{media_type};base64,{photo_data}" alt="Volunteer portrait">'
    substitutions = {
        '<div class="photo">VOLUNTEER<br>PHOTO</div>': portrait,
        '<h1>Sample Volunteer</h1>': f'<h1>{html.escape(application.full_name)}</h1>',
        'HBPL-VOL-00001</p>': f'{html.escape(application.volunteer_id)}</p>',
        'Exam Coordinator</p>': f'{html.escape(application.approved_role)}</p>',
        '<time datetime="2026-12-09">09 Dec 2026</time>': (
            f'<time datetime="{application.reviewed_at:%Y-%m-%d}">'
            f'{application.reviewed_at:%d %b %Y}</time>'
        ),
        '<footer class="strip">SAMPLE</footer>': '<footer class="strip">APPROVED</footer>',
        'href="https://myhbpl.org">myhbpl.org</a>': (
            f'href="{html.escape(website, quote=True)}">'
            f'{html.escape(website.removeprefix("https://").removeprefix("http://").rstrip("/"))}</a>'
        ),
    }
    for original, replacement in substitutions.items():
        if markup.count(original) != 1:
            raise ValueError("Volunteer ID card template does not match expected structure")
        markup = markup.replace(original, replacement, 1)
    return HTML(string=markup, base_url=str(TEMPLATE.parent)).write_pdf()
