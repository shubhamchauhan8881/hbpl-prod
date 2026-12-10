"""Generate a synthetic Class 5 pair for layout review; no real exam questions."""
import os
import sys
from io import BytesIO
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pypdfium2
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hbpl_project.settings")
import django
django.setup()
from exams.question_papers import render_pdf

sections = [("Mathematics", 10), ("Science", 10), ("English", 5), ("Computer", 10), ("Hindi", 5), ("General Knowledge", 10)]
questions = []
for section, count in sections:
    for number in range(count):
        question = ("निम्नलिखित में सही उत्तर चुनिए।" if section == "Hindi" else
                    f"Choose the correct answer for the {section.lower()} question {number + 1}.")
        questions.append({"section": section, "question": question, "a": "पहला" if section == "Hindi" else "First answer",
                          "b": "दूसरा" if section == "Hindi" else "Second answer", "c": "तीसरा" if section == "Hindi" else "Third answer",
                          "d": "चौथा" if section == "Hindi" else "Fourth answer", "correct": "A", "marks": "2"})
paper = SimpleNamespace(exam=SimpleNamespace(name="General Aptitude Competition 2027"), class_name="5", paper_code="GAC27-C5",
                        status="finalized", questions=questions, duration_minutes=90, marks_per_question=Decimal("2"), negative_marking=Decimal("0"),
                        instructions="Each correct answer earns 2 marks. There is no negative marking. Fill the matching OMR bubble using a blue or black ballpoint pen.")
folder = Path(__file__).resolve().parent
for kind, name in [("paper", "sample-class-5-question-paper"), ("omr", "sample-class-5-omr")]:
    pdf = render_pdf(paper, kind)
    (folder / f"{name}.pdf").write_bytes(pdf)
    document = pypdfium2.PdfDocument(pdf)
    for index in range(min(len(document), 2)):
        document[index].render(scale=1.2).to_pil().save(folder / f"{name}-{index + 1}.png")
    print(kind, "pages", len(PdfReader(BytesIO(pdf)).pages))
