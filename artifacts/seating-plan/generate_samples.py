"""Generate synthetic seating PDF samples and PNG previews for design review."""
import sys
import os
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pypdfium2
from pypdf import PdfReader
from io import BytesIO

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hbpl_project.settings")
import django  # noqa: E402
django.setup()

from exams.seating import plan_data  # noqa: E402
from exams.seating_pdf import render_seating_pdf  # noqa: E402


def assignment(number, room, desk, seat, class_name, long=False):
    return {
        "application_id": number, "room": room, "desk": desk, "seat": seat,
        "roll_number": f"HBPL27-{number:05d}" if not long else f"HBPL27-LONG-ROLL-NUMBER-{number:05d}",
        "student_name": f"Sample Candidate {number}" if not long else "Sample Candidate with a Longer Full Name for Wrapping Across Multiple Lines",
        "class_name": class_name,
    }


rooms = [
    {"label": "Room A", "desks": [{"label": f"Desk {i+1}", "capacity": 3 if i in (0, 3) else 4} for i in range(5)]},
    {"label": "Room Empty", "desks": [{"label": f"Desk {i+1}", "capacity": 4} for i in range(2)]},
    {"label": "Large Room", "desks": [{"label": f"Desk {i+1}", "capacity": 4} for i in range(12)]},
]
assignments = []
number = 1
for room_index in (0, 2):
    for desk_index, desk in enumerate(rooms[room_index]["desks"]):
        for seat in range(1, desk["capacity"] + 1):
            if room_index == 0 and desk_index == 2 and seat == 4:
                continue
            assignments.append(assignment(number, room_index, desk_index, seat, str(5 + (seat - 1)), number == 1))
            number += 1

exam = SimpleNamespace(name="General Aptitude Competition 2027", exam_date=date(2027, 4, 18))
centre = SimpleNamespace(name="North Examination Centre")
plan = SimpleNamespace(rooms=rooms, assignments=assignments, status="published")
rows = plan_data(plan, [])
out_dir = Path(__file__).resolve().parent

for kind, title in (("plan", "room-wise-seating-plan"), ("attendance", "invigilator-attendance-sheet")):
    data = render_seating_pdf(exam, centre, plan, kind, rows)
    (out_dir / f"sample-{title}.pdf").write_bytes(data)
    document = pypdfium2.PdfDocument(data)
    texts = [page.extract_text() for page in PdfReader(BytesIO(data)).pages]
    previews = {
        "populated": 0,
        "empty": next(index for index, text in enumerate(texts) if "Room Empty" in text),
        "continuation": next(index for index, text in enumerate(texts) if "Large Room" in text and "Room continued" in text),
    }
    for suffix, page_index in previews.items():
        image = document[page_index].render(scale=1.6).to_pil()
        image.save(out_dir / f"sample-{title}-{suffix}.png")
    print(f"{kind}: {len(document)} pages")
