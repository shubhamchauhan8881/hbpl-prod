"""
Admit card generation utilities.

Renders staff-authored HTML templates with student/exam data, or overlays data
onto existing PDF templates using reportlab + pypdf.
"""
import re
import base64
import mimetypes
import io
import os
from datetime import date
from functools import lru_cache

from django.conf import settings
from django.template import Context, Template
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas

try:
    from pypdf import PdfReader, PdfWriter
    _PYPDF_AVAILABLE = True
except ImportError:
    _PYPDF_AVAILABLE = False

# ---------------------------------------------------------------------------
# Default HTML template used when an exam has no uploaded document template.
# ---------------------------------------------------------------------------
TEMPLATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "HBPL_Admit_Card_2027_Seating_Plan (2).html",
)
DEVANAGARI_FONT_PATH = os.path.join(
    settings.BASE_DIR, "api", "assets", "fonts", "NotoSansDevanagari-Regular.ttf"
)

# ---------------------------------------------------------------------------
# Layout constants (in PDF points; template is A4 portrait — 595.28 x 841.89)
# ---------------------------------------------------------------------------
PAGE_WIDTH = 595.28
PAGE_HEIGHT = 841.89

# Field positions match the current HBPL 2027 A4 admit-card template. Values
# start to the right of the printed labels and use the same baselines as them.
VALUE_X = 124
NAME_Y = 563
ROLL_Y = 536
CLASS_Y = 509
DOB_Y = 482
SCHOOL_Y = 455
CENTER_Y = 398
ADDRESS_Y = 368

# Colour for text overlay
TEXT_COLOR = HexColor("#000000")  # black


def _title_case(text: str) -> str:
    return (text or "").strip().title()



def _split_ordinal(val: str):
    # Returns (number, suffix) or (original, "") if not ordinal
    try:
        num = int(val)
        if 10 <= (num % 100) <= 20:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(num % 10, "th")
        return str(num), suffix
    except Exception:
        match = re.fullmatch(r"class\s*(\d+)", val, flags=re.IGNORECASE)
        if match:
            num = int(match.group(1))
            if 10 <= (num % 100) <= 20:
                suffix = "th"
            else:
                suffix = {1: "st", 2: "nd", 3: "rd"}.get(num % 10, "th")
            return f"{num}", suffix
    return val, ""


def _build_overlay(
    full_name: str,
    date_of_birth: date,
    roll_number: str,
    class_name: str,
    examination_center: str,
    center_address: str,
    school_name: str = "",
    page_width: float = PAGE_WIDTH,
    page_height: float = PAGE_HEIGHT,
) -> bytes:
    """
    Build a transparent PDF page with the student admit card data written in
    the correct positions. Returns raw PDF bytes.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_width, page_height))
    c.scale(page_width / PAGE_WIDTH, page_height / PAGE_HEIGHT)
    c.setFillColor(TEXT_COLOR)

    def draw_fitted(value, x, y, max_width, font_size=10):
        value = (value or "").strip()
        while font_size > 7 and c.stringWidth(value, "Helvetica-Bold", font_size) > max_width:
            font_size -= 0.5
        c.setFont("Helvetica-Bold", font_size)
        c.drawString(x, y, value)

    # Candidate details: place values in the blank column after each printed label.
    draw_fitted(_title_case(full_name), VALUE_X, NAME_Y, 285, 10)

    draw_fitted(roll_number, VALUE_X, ROLL_Y, 285, 10)

    # Draw class with superscript suffix if ordinal
    c.setFont("Helvetica-Bold", 10)
    class_val = (class_name or "").strip()
    class_main, class_sup = _split_ordinal(class_val)
    if class_sup:
        draw_fitted(class_main, VALUE_X, CLASS_Y, 245, 10)
        x = VALUE_X + c.stringWidth(class_main, "Helvetica-Bold", 10)
        c.setFont("Helvetica-Bold", 7)
        c.drawString(x, CLASS_Y + 5, class_sup)
    else:
        draw_fitted(_title_case(class_name), VALUE_X, CLASS_Y, 245, 10)

    dob_text = date_of_birth.strftime("%d-%m-%Y") if date_of_birth else ""
    draw_fitted(dob_text, VALUE_X, DOB_Y, 285, 10)
    draw_fitted(_title_case(school_name), VALUE_X, SCHOOL_Y, 285, 10)

    draw_fitted(_title_case(examination_center), VALUE_X, CENTER_Y, 285, 9.5)
    if center_address:
        words = re.sub(r"[,\n]+", " ", center_address).split()
        lines = []
        current_line = ""
        for word in words:
            candidate = f"{current_line} {word}".strip()
            if current_line and c.stringWidth(candidate, "Helvetica-Bold", 9.5) > 285:
                lines.append(current_line)
                current_line = word
            else:
                current_line = candidate
        if current_line:
            if len(lines) == 2:
                lines[-1] = f"{lines[-1]} {current_line}"
            else:
                lines.append(current_line)
        for index, line in enumerate(lines[:2]):
            draw_fitted(_title_case(line), VALUE_X, ADDRESS_Y - index * 13, 285, 9.5)

    c.save()
    buf.seek(0)
    return buf.read()


def _format_date(value, empty=""):
    return value.strftime("%d %B %Y") if hasattr(value, "strftime") else (str(value) if value else empty)


def _format_time(value):
    return value.strftime("%I:%M %p").lstrip("0") if hasattr(value, "strftime") else (str(value) if value else "")


def _file_data_uri(upload):
    if not upload:
        return ""
    name = getattr(upload, "name", "")
    try:
        if hasattr(upload, "open"):
            upload.open("rb")
            data = upload.read()
            upload.close()
        else:
            with open(os.fspath(upload), "rb") as source:
                data = source.read()
    except (OSError, ValueError):
        return ""
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}"


@lru_cache(maxsize=1)
def _devanagari_font_data_uri():
    """Return the bundled Hindi font as a safe, renderer-local data URI."""
    try:
        with open(DEVANAGARI_FONT_PATH, "rb") as source:
            encoded = base64.b64encode(source.read()).decode("ascii")
    except OSError:
        return ""
    return f"data:font/ttf;base64,{encoded}"


def _render_html_admit_card(registration, template_path, exam=None) -> bytes:
    try:
        from weasyprint import HTML
        from weasyprint.urls import URLFetcher
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "HTML admit cards require WeasyPrint and its native Pango libraries. "
            "Follow the setup notes in DEPLOY.md."
        ) from exc

    exam = exam or getattr(registration, "exam", None)
    start_time = getattr(exam, "exam_start_time", None) if exam else None
    end_time = getattr(exam, "exam_end_time", None) if exam else None
    exam_time = " - ".join(filter(None, (_format_time(start_time), _format_time(end_time))))
    duration = ""
    if start_time and end_time and hasattr(start_time, "hour") and hasattr(end_time, "hour"):
        minutes = (end_time.hour * 60 + end_time.minute - start_time.hour * 60 - start_time.minute) % (24 * 60)
        duration = f"{minutes // 60} Hour{'' if minutes // 60 == 1 else 's'} {minutes % 60} Minutes" if minutes else ""

    centre = getattr(registration, "examination_center", "") or getattr(registration, "centre_name", "")
    centre_address = getattr(registration, "center_address", "") or getattr(registration, "centre_address", "")
    roll_number = getattr(registration, "roll_number", "") or ""
    enrollment_number = (
        getattr(registration, "enrollment_number", "")
        or getattr(registration, "application_number", "")
        or roll_number
    )
    exam_date = getattr(exam, "exam_date", None) if exam else None
    seat_assignment = getattr(registration, "seat_assignment", None) or {}
    centre_obj = getattr(registration, "centre", None)
    if centre_obj:
        centre = centre_obj.name
        centre_address = ", ".join(filter(None, [
            centre_obj.address, centre_obj.city, centre_obj.district, centre_obj.state, centre_obj.postal_code,
        ]))
    context = {
        "exam_name": getattr(exam, "name", "") if exam else getattr(registration, "exam_name", ""),
        "exam_session": getattr(getattr(exam, "session", None), "name", "") if exam else "",
        "exam_code": getattr(exam, "code", "") if exam else "",
        "exam_date": _format_date(exam_date, "To be announced"),
        "exam_weekday": exam_date.strftime("%A") if exam_date else "",
        "reporting_time": _format_time(getattr(exam, "reporting_time", None)) if exam else "",
        "exam_time": exam_time,
        "exam_duration": duration,
        "student_name": getattr(registration, "full_name", ""),
        "application_number": enrollment_number,
        "enrollment_number": enrollment_number,
        "roll_number": roll_number or enrollment_number,
        "student_class": getattr(registration, "class_name", "") or "",
        "student_dob": _format_date(getattr(registration, "date_of_birth", None)),
        "school_name": getattr(registration, "school_name", "") or "",
        "centre_name": centre,
        "centre_address": centre_address,
        "room_name": seat_assignment.get("room", ""),
        "desk_name": seat_assignment.get("desk", ""),
        "seat_number": seat_assignment.get("seat", ""),
        "student_photo_data_uri": _file_data_uri(
            getattr(registration, "student_photo", None) or getattr(registration, "student_image", None)
        ),
        "student_signature_data_uri": _file_data_uri(
            getattr(registration, "student_signature", None) or getattr(registration, "signature_image", None)
        ),
        "devanagari_font_data_uri": _devanagari_font_data_uri(),
    }

    with open(template_path, "r", encoding="utf-8-sig") as source:
        template = source.read()
    # Older exam-specific uploads used this label and omitted the barcode
    # bars. Keep those existing templates aligned with the current HBPL card.
    template = template.replace("ENROLLMENT NUMBER", "APPLICATION NUMBER")
    template = template.replace(
        '<div class="barcode"><strong>{{ enrollment_number }}</strong></div>',
        '<div class="barcode"><span class="barcode-bars" aria-hidden="true"></span>'
        '<strong>{{ enrollment_number }}</strong></div>',
    )
    if ".barcode-bars" not in template:
        template = template.replace(
            ".barcode img { display:block; width:100%; height:10mm; margin:0 auto .8mm; }",
            ".barcode img,.barcode-bars { display:block; width:100%; height:10mm; margin:0 auto .8mm; }\n"
            ".barcode-bars { background:repeating-linear-gradient(90deg,#111 0 1px,#fff 1px 2px,#111 2px 4px,#fff 4px 5px,#111 5px 6px,#fff 6px 9px,#111 9px 11px,#fff 11px 13px); }",
        )
    html = Template(template).render(Context(context))
    if seat_assignment and 'data-seating-field="room"' in html:
        from html import escape
        for field, value in (
            ("room", seat_assignment.get("room", "")),
            ("desk", seat_assignment.get("desk", "")),
            ("seat", seat_assignment.get("seat", "")),
        ):
            html = re.sub(
                rf'(<(?:td|dd)[^>]*data-seating-field="{field}"[^>]*>).*?(</(?:td|dd)>)',
                lambda match: match.group(1) + escape(str(value)) + match.group(2),
                html, count=1, flags=re.IGNORECASE | re.DOTALL,
            )

    # Embedded data images are permitted; local-file and network URLs are blocked.
    fetcher = URLFetcher(allowed_protocols={"data"})
    try:
        return HTML(string=html, url_fetcher=fetcher).write_pdf()
    except Exception as exc:
        raise RuntimeError(f"Could not render the HTML admit-card template: {exc}") from exc


def generate_admit_card(registration, template_path=None, exam=None) -> bytes:
    """
    Generate an admit card PDF for *registration* from an HTML or PDF template.

    Uses the API-owned HTML template when no exam template is configured.
    Returns the resulting PDF as raw bytes.
    """
    template_path = template_path or TEMPLATE_PATH
    if not os.path.exists(template_path):
        raise RuntimeError(
            f"Admit card template not found at: {template_path}"
        )

    if os.path.splitext(template_path)[1].lower() in {".html", ".htm"}:
        with open(template_path, "r", encoding="utf-8-sig") as source:
            html_template = source.read()
        # A saved HTML file without student data placeholders is only a blank
        # layout. Render the official data-driven HBPL template instead.
        required_fields = ("student_name", "roll_number", "student_dob")
        if any(
            not re.search(r"{{\s*" + field + r"\s*}}", html_template)
            for field in required_fields
        ):
            template_path = TEMPLATE_PATH
        return _render_html_admit_card(registration, template_path, exam=exam)

    if not _PYPDF_AVAILABLE:
        raise RuntimeError("pypdf is required to use a PDF admit-card template.")

    # Build the overlay page with the student's data
    template_reader = PdfReader(template_path)
    template_page = template_reader.pages[0]
    overlay_bytes = _build_overlay(
        full_name=registration.full_name,
        date_of_birth=registration.date_of_birth,
        roll_number=registration.roll_number,
        class_name=registration.class_name or "",
        examination_center=registration.examination_center or "",
        center_address=registration.center_address or "",
        school_name=getattr(registration, "school_name", "") or "",
        page_width=float(template_page.mediabox.width),
        page_height=float(template_page.mediabox.height),
    )

    # Merge overlay onto the template
    overlay_reader = PdfReader(io.BytesIO(overlay_bytes))
    overlay_page = overlay_reader.pages[0]

    # Merge: overlay is transparent where no content is drawn
    template_page.merge_page(overlay_page)

    writer = PdfWriter()
    writer.add_page(template_page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)
    return output.read()
