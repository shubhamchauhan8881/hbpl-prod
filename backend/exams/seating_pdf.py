"""Print-ready staff seating and attendance PDFs from a saved plan snapshot."""
from io import BytesIO
from pathlib import Path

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
PLAN_BLOCK_WIDTH = (RIGHT - LEFT - 26) / 2
PLAN_BLOCKS = (LEFT, LEFT + PLAN_BLOCK_WIDTH + 26)
PLAN_FIELDS = ((8, 26, "SEAT"), (39, 91, "ROLL NUMBER"), (137, 172, "STUDENT NAME"), (316, 52, "CLASS"))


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


def _header(pdf, exam, centre, room, kind, plan_status, capacity, assigned, page, continued):
    title = "Room-wise Seating Plan" if kind == "plan" else "Invigilator Attendance Sheet"
    if kind == "plan":
        if LOGO.is_file():
            size = 31
            pdf.drawImage(ImageReader(str(LOGO)), PAGE_W / 2 - size / 2, PAGE_H - 48, width=size, height=size,
                          preserveAspectRatio=True, mask="auto", anchor="c")
        pdf.setFillColor(NAVY)
        pdf.setFont("Helvetica-Bold", 16)
        pdf.drawCentredString(PAGE_W / 2, PAGE_H - 62, title)
        pdf.setFillColor(MUTED)
        pdf.setFont("Helvetica", 9.5)
        pdf.drawCentredString(PAGE_W / 2, PAGE_H - 76, exam.name.upper())
        pdf.setStrokeColor(colors.HexColor("#c49a53"))
        pdf.setLineWidth(1.5)
        pdf.line(PAGE_W / 2 - 28, PAGE_H - 83, PAGE_W / 2 + 28, PAGE_H - 83)
        meta_top, meta_height = PAGE_H - 91, 29
        pdf.setFillColor(PALE)
        pdf.roundRect(LEFT, meta_top - meta_height, RIGHT - LEFT, meta_height, 5, stroke=0, fill=1)
        # Keep the four metadata fields in a balanced two-by-two row.
        fields = [("Centre", centre.name, LEFT + 9, PLAN_BLOCK_WIDTH - 12),
                  ("Room", room["label"], PAGE_W / 2 + 9, PLAN_BLOCK_WIDTH - 12),
                  ("Exam Date", exam.exam_date.strftime("%d %B %Y") if exam.exam_date else "To be announced",
                   LEFT + 9, PLAN_BLOCK_WIDTH - 12),
                  ("Status", plan_status.title(), PAGE_W / 2 + 9, PLAN_BLOCK_WIDTH - 12)]
        for index, (label, value, x, width) in enumerate(fields):
            top = meta_top - (5 if index < 2 else 17)
            pdf.setFillColor(MUTED)
            pdf.setFont("Helvetica-Bold", 6.2)
            pdf.drawString(x, top, label.upper())
            pdf.setFillColor(INK)
            pdf.setFont("Helvetica", 7.5)
            pdf.drawString(x + 55, top, _wrapped(value, width - 58, size=7.5)[0])
        summary_y = PAGE_H - 133
        pdf.setFillColor(NAVY)
        pdf.setFont("Helvetica-Bold", 8.5)
        pdf.drawString(LEFT, summary_y, f"CAPACITY  {capacity}     ASSIGNED  {assigned}     VACANT  {capacity - assigned}")
        if continued:
            pdf.setFillColor(MUTED)
            pdf.setFont("Helvetica", 7.5)
            pdf.drawRightString(RIGHT, summary_y, "Room continued")
        pdf.setStrokeColor(LINE)
        pdf.setLineWidth(0.6)
        pdf.line(LEFT, summary_y - 7, RIGHT, summary_y - 7)
        table_top = PAGE_H - 151
        for block_x in PLAN_BLOCKS:
            pdf.setFillColor(PALE)
            pdf.roundRect(block_x, table_top - 14, PLAN_BLOCK_WIDTH, 14, 3, stroke=0, fill=1)
            pdf.setFillColor(NAVY)
            pdf.setFont("Helvetica-Bold", 6.2)
            for offset, _, label in PLAN_FIELDS:
                pdf.drawString(block_x + offset, table_top - 9.5, label)
        pdf.setStrokeColor(colors.HexColor("#d9e0e8"))
        pdf.setDash(2, 3)
        pdf.line(PAGE_W / 2, table_top - 18, PAGE_W / 2, BOTTOM + 4)
        pdf.setDash()
        return table_top - 20
    if LOGO.is_file():
        logo_size = 42 if kind == "plan" else 52
        logo_y = PAGE_H - 66 if kind == "plan" else PAGE_H - 77
        pdf.drawImage(ImageReader(str(LOGO)), LEFT, logo_y, width=logo_size, height=logo_size, preserveAspectRatio=True, mask="auto")
    pdf.setFillColor(NAVY)
    if kind == "plan":
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(84, PAGE_H - 31, title)
        pdf.setFont("Helvetica", 8.5)
        _lines(pdf, _wrapped(exam.name, 700, size=8.5)[:1], 84, PAGE_H - 46, size=8.5, leading=10)
        rule_y = PAGE_H - 64
    else:
        pdf.setFont("Helvetica-Bold", 17)
        pdf.drawString(91, PAGE_H - 39, title)
        pdf.setFont("Helvetica", 10)
        _lines(pdf, _wrapped(exam.name, 695, size=10)[:2], 91, PAGE_H - 56, size=10, leading=12)
        rule_y = PAGE_H - 83
    pdf.setStrokeColor(NAVY)
    pdf.setLineWidth(1.2)
    pdf.line(LEFT, rule_y, RIGHT, rule_y)

    meta_top = PAGE_H - (70 if kind == "plan" else 91)
    meta_height = 28 if kind == "plan" else 39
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

    summary_y = PAGE_H - (106 if kind == "plan" else 145)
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

    table_top = PAGE_H - (123 if kind == "plan" else 174)
    table_header_height = 17 if kind == "plan" else 20
    pdf.setFillColor(PALE)
    pdf.rect(LEFT, table_top - table_header_height, RIGHT - LEFT, table_header_height, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 8)
    headings = [(38, "S. NO."), (75, "DESK"), (145, "SEAT"), (184, "ROLL NUMBER"),
                (315, "STUDENT NAME"), (531, "CLASS"), (590, "PRESENT / ABSENT"), (696, "STUDENT SIGNATURE")]
    for x, text in headings:
        pdf.drawString(x, table_top - 13, text)
    return table_top - (table_header_height + 4 if kind == "plan" else 25)


def _footer(pdf, page):
    pdf.setStrokeColor(LINE)
    pdf.line(LEFT, 34, RIGHT, 34)
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 7.5)
    pdf.drawString(LEFT, 23, "HBPL  |  Examination seating record")
    pdf.drawRightString(RIGHT, 23, f"Page {page}")
    pdf.showPage()


def _plan_block(pdf, x, y, desk, desk_rows):
    """Draw one desk and its seats within a classroom-style half-page column."""
    header_height, row_height = 12, 10
    pdf.setFillColor(colors.HexColor("#eaf0f6"))
    pdf.roundRect(x, y - header_height, PLAN_BLOCK_WIDTH, header_height, 2, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.setFont("Helvetica-Bold", 7.2)
    pdf.drawString(x + 8, y - 8.5, desk["label"].upper())
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica-Bold", 6.3)
    pdf.drawRightString(x + PLAN_BLOCK_WIDTH - 8, y - 8.5, f'{desk["capacity"]} SEATS')
    y -= header_height
    for row in desk_rows:
        vacant = not row["application_id"]
        values = (str(row["seat"]), "Vacant" if vacant else row["roll_number"],
                  "" if vacant else row["student_name"], "" if vacant else row["class_name"])
        pdf.setFillColor(MUTED if vacant else INK)
        pdf.setFont("Helvetica", 7.1)
        for value, (offset, width, _) in zip(values, PLAN_FIELDS):
            text = _wrapped(value, width, size=7.1)[0]
            pdf.drawString(x + offset, y - 7.4, text)
        pdf.setStrokeColor(LINE)
        pdf.setLineWidth(0.35)
        pdf.line(x + 5, y - row_height, x + PLAN_BLOCK_WIDTH - 5, y - row_height)
        y -= row_height
    return y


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
    pdf = canvas.Canvas(output, pagesize=landscape(A4))
    pdf.setTitle(f"HBPL {('Seating Plan' if kind == 'plan' else 'Attendance Sheet')} - {exam.name} - {centre.name}")
    page = 1
    for room_index, room in enumerate(plan.rooms):
        room_rows = [row for row in rows if row["room_index"] == room_index]
        capacity = len(room_rows)
        assigned_rows = [row for row in room_rows if row["application_id"]]

        def begin(continued=False):
            return _header(pdf, exam, centre, room, kind, plan.status, capacity, len(assigned_rows), page, continued)

        y = begin()
        if not assigned_rows:
            pdf.setFillColor(MUTED)
            pdf.setFont("Helvetica-Oblique", 11)
            pdf.drawCentredString(PAGE_W / 2, y - 45, "No students assigned to this room.")
            if kind == "attendance":
                _attendance_signoff(pdf, y - 80)
            _footer(pdf, page)
            page += 1
            continue

        if kind == "plan":
            desk_groups = []
            for desk_index, desk in enumerate(room["desks"]):
                desk_rows = [row for row in room_rows if row["desk_index"] == desk_index]
                desk_groups.append((desk, desk_rows))
            split_at = (len(desk_groups) + 1) // 2
            left_desks, right_desks = desk_groups[:split_at], desk_groups[split_at:]
            for row_index in range(max(len(left_desks), len(right_desks))):
                # Each row of the classroom has a left and a right desk. Keep
                # both sides aligned and move the complete pair to a new page
                # only for unusually large room plans.
                heights = []
                for side in (left_desks, right_desks):
                    if row_index < len(side):
                        heights.append(12 + 10 * len(side[row_index][1]))
                pair_height = max(heights, default=12)
                if y - pair_height < BOTTOM:
                    _footer(pdf, page)
                    page += 1
                    y = begin(True)
                for block_x, side in zip(PLAN_BLOCKS, (left_desks, right_desks)):
                    if row_index < len(side):
                        desk, desk_rows = side[row_index]
                        _plan_block(pdf, block_x, y, desk, desk_rows)
                y -= pair_height + 4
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
