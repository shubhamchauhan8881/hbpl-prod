"""Print-ready staff seating and attendance PDFs from a saved plan snapshot."""
from io import BytesIO
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth


PAGE_W, PAGE_H = landscape(A4)
LEFT, RIGHT, BOTTOM = 32, PAGE_W - 32, 43
NAVY = colors.HexColor("#132a47")
INK = colors.HexColor("#203247")
MUTED = colors.HexColor("#526276")
LINE = colors.HexColor("#cbd3dc")
PALE = colors.HexColor("#f3f6f9")
LOGO = Path(__file__).resolve().parents[2] / "frontend" / "public" / "hbpl_logo-removebg-preview.png"
PLAN_PAGE_W, PLAN_PAGE_H = A4
PLAN_MARGIN = 24
PLAN_RIGHT = PLAN_PAGE_W - PLAN_MARGIN
PLAN_BLOCK_GAP = 11
PLAN_CARD_WIDTH = (PLAN_RIGHT - PLAN_MARGIN - PLAN_BLOCK_GAP) / 2
PLAN_CARD_X = (PLAN_MARGIN, PLAN_MARGIN + PLAN_CARD_WIDTH + PLAN_BLOCK_GAP)
PLAN_CARD_HEIGHT = 110
PLAN_CARD_STEP = 119
PLAN_CARD_TOP = 680
PLAN_CARD_FIELDS = ((8, 42, "SEAT"), (55, 81, "ROLL NUMBER"), (142, 95, "STUDENT NAME"), (245, 20, "CLASS"))
PLAN_CARD_HEADER_X = (55, 142, 236)


def _wrapped(value, width, font="Helvetica", size=8.3):
    lines, current = [], ""
    for word in str(value or "").split():
        candidate = f"{current} {word}" if current else word
        if stringWidth(candidate, font, size) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        chunk = ""
        for char in word:
            if chunk and stringWidth(chunk + char, font, size) > width:
                lines.append(chunk)
                chunk = char
            else:
                chunk += char
        current = chunk
    if current:
        lines.append(current)
    return lines or [""]


def _lines(pdf, lines, x, top, font="Helvetica", size=8.3, leading=10):
    pdf.setFont(font, size)
    for index, line in enumerate(lines):
        pdf.drawString(x, top - index * leading, line)


def _time_label(value):
    return value.strftime("%I:%M %p").lstrip("0").lower() if value else ""


def _header(pdf, exam, centre, room, kind, plan_status, capacity, assigned, page, continued):
    title = "Invigilator Attendance Sheet"
    if kind == "plan":
        # Portrait A4 room roster styled to match the supplied ten-desk sample.
        pdf.setFillColor(colors.HexColor("#c99743"))
        pdf.rect(PLAN_MARGIN, PLAN_PAGE_H - 24, PLAN_RIGHT - PLAN_MARGIN, 2, stroke=0, fill=1)
        if LOGO.is_file():
            size = 68
            pdf.drawImage(ImageReader(str(LOGO)), 14, PLAN_PAGE_H - 94, width=size, height=size,
                          preserveAspectRatio=True, mask="auto", anchor="c")
        session_name = getattr(getattr(exam, "session", None), "name", "") or "HBPL EXAMINATION"
        pdf.setFillColor(colors.HexColor("#986a2b"))
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawString(83, PLAN_PAGE_H - 45, _wrapped(session_name.upper(), 365, size=9)[0])
        pdf.setFillColor(NAVY)
        title_size = 19
        while title_size > 12 and stringWidth(exam.name, "Helvetica-Bold", title_size) > 375:
            title_size -= 0.5
        pdf.setFont("Helvetica-Bold", title_size)
        pdf.drawString(82, PLAN_PAGE_H - 68, _wrapped(exam.name, 375, "Helvetica-Bold", title_size)[0])
        exam_date = exam.exam_date.strftime("%A, %d %B %Y") if exam.exam_date else "Date to be announced"
        reporting = _time_label(exam.reporting_time) or "Reporting time TBA"
        start = _time_label(exam.exam_start_time)
        end = _time_label(exam.exam_end_time)
        exam_time = f"{start}–{end}" if start and end else "Exam time TBA"
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica", 8.5)
        pdf.drawString(83, PLAN_PAGE_H - 88, _wrapped(f"{exam_date}   •   Reporting {reporting}   •   Exam {exam_time}", 374, size=8.5)[0])
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica-Bold", 7.5)
        pdf.drawString(83, PLAN_PAGE_H - 103, _wrapped(f"CENTRE  •  {centre.name}", 374, "Helvetica-Bold", 7.5)[0])

        room_text = room["label"]
        match = re.search(r"(\d+)", room_text)
        room_number = f"{int(match.group(1)):02d}" if match else room_text[:10].upper()
        pdf.setFillColor(NAVY)
        pdf.roundRect(PLAN_PAGE_W - 124, PLAN_PAGE_H - 86, 100, 51, 7, stroke=0, fill=1)
        pdf.setFillColor(colors.HexColor("#f2cc80"))
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawCentredString(PLAN_PAGE_W - 74, PLAN_PAGE_H - 54, "ROOM")
        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 24)
        pdf.drawCentredString(PLAN_PAGE_W - 74, PLAN_PAGE_H - 78, room_number)

        pdf.setFillColor(NAVY)
        pdf.setFont("Helvetica-Bold", 18)
        pdf.drawString(PLAN_MARGIN, PLAN_PAGE_H - 117, "Seating plan")
        desk_count = len(room["desks"])
        capacities = [desk["capacity"] for desk in room["desks"]]
        seat_summary = f"{assigned} students   /   {desk_count} desks"
        if capacities and len(set(capacities)) == 1:
            seat_summary += f"   /   {capacities[0]} students per desk"
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica", 8.2)
        pdf.drawRightString(PLAN_RIGHT, PLAN_PAGE_H - 116, seat_summary)

        pdf.setFillColor(PALE)
        pdf.roundRect(PLAN_MARGIN, PLAN_PAGE_H - 153, PLAN_RIGHT - PLAN_MARGIN, 22, 5, stroke=0, fill=1)
        pdf.setFillColor(NAVY)
        pdf.setFont("Helvetica-Bold", 8.5)
        pdf.drawCentredString(PLAN_PAGE_W / 2, PLAN_PAGE_H - 145, "FRONT OF ROOM     •     INVIGILATOR")
        return PLAN_CARD_TOP
    if LOGO.is_file():
        pdf.drawImage(ImageReader(str(LOGO)), LEFT, PAGE_H - 77, width=52, height=52,
                      preserveAspectRatio=True, mask="auto")
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawString(91, PAGE_H - 39, title)
    pdf.setFont("Helvetica", 10)
    _lines(pdf, _wrapped(exam.name, 695, size=10)[:2], 91, PAGE_H - 56, size=10, leading=12)
    rule_y = PAGE_H - 83
    pdf.setStrokeColor(NAVY)
    pdf.setLineWidth(1.2)
    pdf.line(LEFT, rule_y, RIGHT, rule_y)

    meta_top = PAGE_H - 91
    meta_height = 39
    pdf.setFillColor(PALE)
    pdf.rect(LEFT, meta_top - meta_height, RIGHT - LEFT, meta_height, stroke=0, fill=1)
    fields = [("Centre", centre.name, LEFT + 4, 175), ("Room", room["label"], 230, 175),
              ("Exam Date", exam.exam_date.strftime("%d %B %Y") if exam.exam_date else "To be announced", 424, 175),
              ("Status", plan_status.title(), 618, 180)]
    for label, value, x, width in fields:
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica-Bold", 7)
        pdf.drawString(x, meta_top - 13, label.upper())
        pdf.setFillColor(INK)
        _lines(pdf, _wrapped(value, width, size=8.6)[:2], x, meta_top - 27, size=8.6, leading=10)

    summary_y = PAGE_H - 145
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(LEFT, summary_y, f"Capacity  {capacity}     Assigned  {assigned}     Vacant  {capacity - assigned}")
    if continued:
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica", 8)
        pdf.drawRightString(RIGHT, summary_y, "Room continued")
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.6)
    pdf.line(LEFT, summary_y - 9, RIGHT, summary_y - 9)

    table_top = PAGE_H - 174
    table_header_height = 20
    pdf.setFillColor(PALE)
    pdf.rect(LEFT, table_top - table_header_height, RIGHT - LEFT, table_header_height, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 8)
    headings = [(38, "S. NO."), (75, "DESK"), (145, "SEAT"), (184, "ROLL NUMBER"),
                (315, "STUDENT NAME"), (531, "CLASS"), (590, "PRESENT / ABSENT"), (696, "STUDENT SIGNATURE")]
    for x, text in headings:
        pdf.drawString(x, table_top - 13, text)
    return table_top - 25


def _footer(pdf, page):
    pdf.setStrokeColor(LINE)
    pdf.line(LEFT, 34, RIGHT, 34)
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 7.5)
    pdf.drawString(LEFT, 23, "HBPL  |  Examination seating record")
    pdf.drawRightString(RIGHT, 23, f"Page {page}")
    pdf.showPage()


def _plan_footer(pdf, page):
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.55)
    pdf.line(PLAN_MARGIN + 6, 62, PLAN_MARGIN + 150, 62)
    pdf.line(PLAN_PAGE_W - PLAN_MARGIN - 150, 62, PLAN_RIGHT - 6, 62)
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica-Bold", 7.1)
    pdf.drawString(PLAN_MARGIN, 48, "Invigilator signature")
    pdf.drawRightString(PLAN_RIGHT, 48, "Centre superintendent signature")

    pdf.setFillColor(colors.HexColor("#e9f1f7"))
    pdf.rect(PLAN_MARGIN, 14, PLAN_RIGHT - PLAN_MARGIN, 25, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 6.5)
    pdf.drawString(PLAN_MARGIN + 7, 27, "HBPL Examination Authority")
    pdf.setFont("Helvetica", 6.5)
    pdf.drawCentredString(PLAN_PAGE_W / 2, 27, "For queries visit: www.myhbpl.org")
    brand_width = 121
    pdf.setFillColor(colors.HexColor("#c51d2b"))
    pdf.rect(PLAN_RIGHT - brand_width, 14, 4, 25, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.rect(PLAN_RIGHT - brand_width + 4, 14, brand_width - 4, 25, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 6.4)
    pdf.drawCentredString(PLAN_RIGHT - brand_width / 2 + 2, 29, "POWERED BY JS TECHNOVA")
    pdf.setFont("Helvetica", 4.7)
    pdf.drawCentredString(PLAN_RIGHT - brand_width / 2 + 2, 21, "Digital Solutions  |  Technology  |  Innovation")
    pdf.showPage()


def _plan_block(pdf, x, y, desk, desk_rows):
    """Draw one desk and its seats within a classroom-style half-page column."""
    header_height = 22
    row_height = (PLAN_CARD_HEIGHT - header_height) / max(1, desk["capacity"])
    pdf.setFillColor(colors.HexColor("#dbe5ec"))
    pdf.roundRect(x, y - PLAN_CARD_HEIGHT, PLAN_CARD_WIDTH, PLAN_CARD_HEIGHT, 4, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.roundRect(x + 0.6, y - PLAN_CARD_HEIGHT + 0.6, PLAN_CARD_WIDTH - 1.2,
                  PLAN_CARD_HEIGHT - 1.2, 3.5, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.roundRect(x, y - header_height, PLAN_CARD_WIDTH, header_height, 4, stroke=0, fill=1)
    pdf.rect(x, y - header_height, PLAN_CARD_WIDTH, 5, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 6.4)
    for offset, (_, _, label) in zip(PLAN_CARD_HEADER_X, PLAN_CARD_FIELDS[1:]):
        pdf.drawString(x + offset, y - 13.8, label)
    label_match = re.fullmatch(r"\s*desk\s*(\d+)\s*", desk["label"], re.IGNORECASE)
    desk_label = f"DESK {int(label_match.group(1)):02d}" if label_match else desk["label"].upper()
    pdf.setFillColor(colors.HexColor("#ffd991"))
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(x + 8, y - 14.1, desk_label)
    rows = list(desk_rows)
    for seat_index in range(desk["capacity"]):
        row = rows[seat_index] if seat_index < len(rows) else {"seat": seat_index + 1, "application_id": None}
        vacant = not row["application_id"]
        seat_text = f'Seat {row.get("seat", seat_index + 1)}'
        values = (seat_text, "Vacant" if vacant else row.get("roll_number", ""),
                  "" if vacant else row.get("student_name", ""), "" if vacant else row.get("class_name", ""))
        baseline = y - header_height - row_height * (seat_index + 0.65)
        pdf.setFillColor(MUTED if vacant else INK)
        for index, (value, (offset, width, _)) in enumerate(zip(values, PLAN_CARD_FIELDS)):
            font = "Helvetica-Bold" if index == 0 else "Helvetica"
            size = 9.5 if index in (0, 2) else 9
            while size > 6.3 and stringWidth(str(value), font, size) > width:
                size -= 0.25
            pdf.setFont(font, size)
            pdf.drawString(x + offset, baseline, str(value))
        pdf.setStrokeColor(colors.HexColor("#dbe4ea"))
        pdf.setLineWidth(0.4)
        row_bottom = y - header_height - row_height * (seat_index + 1)
        pdf.line(x + 5, row_bottom, x + PLAN_CARD_WIDTH - 5, row_bottom)


def _attendance_row(pdf, y, number, row):
    columns = [(str(number), 38, 32), (row["desk"], 75, 60), (str(row["seat"]), 145, 32),
               (row["roll_number"], 184, 119), (row["student_name"], 315, 204), (row["class_name"], 531, 50)]
    wrapped = [_wrapped(value, width, size=7.9) for value, _, width in columns]
    height = max(33, max(len(lines) for lines in wrapped) * 10 + 12)
    pdf.setFillColor(INK)
    for lines, (_, x, _) in zip(wrapped, columns):
        _lines(pdf, lines, x, y - 12, size=7.9)
    pdf.setStrokeColor(LINE)
    pdf.setLineWidth(0.65)
    pdf.rect(LEFT, y - height, RIGHT - LEFT, height, stroke=1, fill=0)
    for x in (70, 140, 179, 310, 526, 585, 691):
        pdf.line(x, y, x, y - height)
    return y - height, height


def _attendance_signoff(pdf, y):
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 8.5)
    pdf.drawString(LEFT + 3, y - 23, "Total Present: ________")
    pdf.drawString(LEFT + 170, y - 23, "Total Absent: ________")
    pdf.drawString(LEFT + 340, y - 23, "Invigilator Name: ____________________")
    pdf.drawString(LEFT + 610, y - 23, "Signature: _____________")


def render_seating_pdf(exam, centre, plan, kind, rows):
    output = BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4 if kind == "plan" else landscape(A4))
    pdf.setTitle(f"HBPL {('Seating Plan' if kind == 'plan' else 'Attendance Sheet')} - {exam.name} - {centre.name}")
    page = 1
    for room_index, room in enumerate(plan.rooms):
        room_rows = [row for row in rows if row["room_index"] == room_index]
        capacity = len(room_rows)
        assigned_rows = [row for row in room_rows if row["application_id"]]

        def begin(continued=False):
            return _header(pdf, exam, centre, room, kind, plan.status, capacity, len(assigned_rows), page, continued)

        y = begin()
        if not assigned_rows and kind == "attendance":
            pdf.setFillColor(MUTED)
            pdf.setFont("Helvetica-Oblique", 11)
            pdf.drawCentredString(PAGE_W / 2, y - 45, "No students assigned to this room.")
            _attendance_signoff(pdf, y - 80)
            _footer(pdf, page)
            page += 1
            continue

        if kind == "plan":
            desk_groups = []
            for desk_index, desk in enumerate(room["desks"]):
                desk_rows = [row for row in room_rows if row["desk_index"] == desk_index]
                desk_groups.append((desk, desk_rows))
            # Five paired rows provide the same classroom view as the supplied
            # reference: desks 1–5 on the left and 6–10 on the right.
            for chunk_start in range(0, len(desk_groups), 10):
                if chunk_start:
                    y = begin(True)
                desk_chunk = desk_groups[chunk_start:chunk_start + 10]
                left_desks, right_desks = desk_chunk[:5], desk_chunk[5:]
                for row_index in range(5):
                    for x, side in zip(PLAN_CARD_X, (left_desks, right_desks)):
                        if row_index < len(side):
                            desk, desk_rows = side[row_index]
                            card_top = PLAN_CARD_TOP - row_index * PLAN_CARD_STEP
                            _plan_block(pdf, x, card_top, desk, desk_rows)
                _plan_footer(pdf, page)
                page += 1
            continue
        else:
            for number, row in enumerate(assigned_rows, 1):
                values = (str(number), row["desk"], str(row["seat"]), row["roll_number"], row["student_name"], row["class_name"])
                needed = max(33, max(len(_wrapped(value, width, size=7.9)) for value, width in zip(values, (32, 60, 32, 119, 204, 50))) * 10 + 12)
                if y - needed < BOTTOM + 45:
                    _footer(pdf, page); page += 1; y = begin(True)
                y, _ = _attendance_row(pdf, y, number, row)
            if y < BOTTOM + 45:
                _footer(pdf, page); page += 1; y = begin(True)
            _attendance_signoff(pdf, y)
            _footer(pdf, page)
        page += 1
    pdf.save()
    return output.getvalue()
