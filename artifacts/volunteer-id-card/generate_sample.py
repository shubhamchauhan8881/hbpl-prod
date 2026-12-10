"""Render a dummy volunteer ID card for design review."""
import os
import sys
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pypdfium2
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hbpl_project.settings")
import django  # noqa: E402
django.setup()
from django.core.files.base import ContentFile  # noqa: E402
from api.volunteer_card import render_volunteer_card  # noqa: E402

photo = Image.new("RGB", (360, 420), "#dce8ee")
draw = ImageDraw.Draw(photo)
draw.ellipse((110, 64, 250, 204), fill="#8da6bb")
draw.rounded_rectangle((66, 220, 294, 420), radius=80, fill="#527593")
output = BytesIO()
photo.save(output, format="PNG")
dummy = SimpleNamespace(photo=ContentFile(output.getvalue(), name="dummy.png"), full_name="Sample Volunteer",
                        volunteer_id="HBPL-VOL-00001", approved_role="Exam Coordinator",
                        reviewed_at=datetime(2026, 12, 9))
pdf = render_volunteer_card(dummy, "https://myhbpl.org")
folder = Path(__file__).resolve().parent
(folder / "sample-volunteer-id-card.pdf").write_bytes(pdf)
document = pypdfium2.PdfDocument(pdf)
document[0].render(scale=2).to_pil().save(folder / "sample-volunteer-id-card.png")
print(f"{len(document)} A4 sheet rendered")
