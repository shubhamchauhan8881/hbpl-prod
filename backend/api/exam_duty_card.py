"""Render exam-duty ID cards and print-ready A4 sheets."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas


CARD_SIZE = (3.375 * 72, 2.125 * 72)
NAVY = colors.HexColor("#172438")
GOLD = colors.HexColor("#dfb75f")
INK = colors.HexColor("#26364a")
MUTED = colors.HexColor("#6c7888")


def _draw_field(pdf, label, value, x, y, width, max_lines=2, font_size=6.2):
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica-Bold", 4.8)
    pdf.drawString(x, y, label.upper())
    y -= 7
    pdf.setFillColor(INK)
    pdf.setFont("Helvetica", font_size)
    lines = simpleSplit(str(value or "—"), "Helvetica", font_size, width)
    for line in lines[:max_lines]:
        pdf.drawString(x, y, line)
        y -= 7
    return y - 1


def draw_exam_duty_card(pdf, application):
    width, height = CARD_SIZE
    pdf.setFillColor(colors.white)
    pdf.roundRect(0, 0, width, height, 7, fill=1, stroke=0)
    pdf.setStrokeColor(colors.HexColor("#cbd2dc"))
    pdf.roundRect(0.5, 0.5, width - 1, height - 1, 7, fill=0, stroke=1)

    pdf.saveState()
    pdf.setFillColor(NAVY)
    pdf.roundRect(0, height - 31, width, 31, 7, fill=1, stroke=0)
    pdf.rect(0, height - 31, width, 7, fill=1, stroke=0)
    pdf.setFillColor(GOLD)
    pdf.rect(0, height - 33, width, 2, fill=1, stroke=0)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 6.5)
    exam_title = simpleSplit(f"HBPL  |  {application.exam.name}", "Helvetica-Bold", 6.5, width - 22)
    pdf.drawString(11, height - 14, exam_title[0] if exam_title else "HBPL EXAMINATION DUTY")
    pdf.setFont("Helvetica-Bold", 8.5)
    pdf.drawString(11, height - 26, "DUTY STAFF ID CARD")
    pdf.restoreState()

    photo_x, photo_y, photo_w, photo_h = 11, 48, 51, 61
    pdf.setFillColor(colors.HexColor("#e9edf2"))
    pdf.roundRect(photo_x, photo_y, photo_w, photo_h, 4, fill=1, stroke=0)
    with application.photo.open("rb") as photo_file:
        pdf.drawImage(ImageReader(photo_file), photo_x + 2, photo_y + 2, photo_w - 4, photo_h - 4,
                      preserveAspectRatio=True, anchor="c", mask="auto")

    signature_x, signature_y, signature_w, signature_h = 12, 32, 48, 12
    with application.signature.open("rb") as signature_file:
        pdf.drawImage(ImageReader(signature_file), signature_x, signature_y, signature_w, signature_h,
                      preserveAspectRatio=True, anchor="c", mask="auto")
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 4.7)
    pdf.drawCentredString(signature_x + signature_w / 2, 27, "SIGNATURE")

    text_x = 71
    text_width = width - text_x - 10
    y = height - 43
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 9)
    name_lines = simpleSplit(application.full_name, "Helvetica-Bold", 9, text_width)
    for line in name_lines[:2]:
        pdf.drawString(text_x, y, line)
        y -= 10
    pdf.setFillColor(INK)
    pdf.setFont("Helvetica-Bold", 5.6)
    role = application.get_duty_role_display().upper()
    pdf.drawString(text_x, y, simpleSplit(role, "Helvetica-Bold", 5.6, text_width)[0])
    y -= 7
    y -= 1
    y = _draw_field(pdf, "School / centre", application.assigned_school_name, text_x, y, text_width)
    y = _draw_field(pdf, "Room number", application.room_number, text_x, y, text_width, max_lines=1)
    _draw_field(pdf, "Centre address", application.assigned_centre_address, text_x, y, text_width, max_lines=2, font_size=5.6)

    pdf.setStrokeColor(colors.HexColor("#dce1e7"))
    pdf.line(10, 21, width - 10, 21)
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 6.5)
    pdf.drawString(11, 10, application.duty_id or "HBPL EXAM DUTY")
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 5)
    pdf.drawRightString(width - 11, 10, "HBPL EXAMINATION TEAM")


def render_exam_duty_card(application):
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=CARD_SIZE, pageCompression=1)
    draw_exam_duty_card(pdf, application)
    pdf.showPage()
    pdf.save()
    return output.getvalue()


def render_exam_duty_sheet(applications):
    output = BytesIO()
    page_width, page_height = A4
    card_width, card_height = CARD_SIZE
    column_gap = 12
    row_gap = 5
    top_margin = 18
    left_margin = (page_width - 2 * card_width - column_gap) / 2
    per_page = 10

    pdf = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    for index, application in enumerate(applications):
        if index and index % per_page == 0:
            pdf.showPage()
        on_page = index % per_page
        row, column = divmod(on_page, 2)
        x = left_margin + column * (card_width + column_gap)
        y = page_height - top_margin - card_height - row * (card_height + row_gap)
        pdf.saveState()
        pdf.setStrokeColor(colors.HexColor("#929ba7"))
        pdf.setDash(2, 2)
        pdf.roundRect(x - 2, y - 2, card_width + 4, card_height + 4, 7, fill=0, stroke=1)
        pdf.setDash()
        pdf.translate(x, y)
        draw_exam_duty_card(pdf, application)
        pdf.restoreState()
    pdf.showPage()
    pdf.save()
    return output.getvalue()
