"""Staff-only question paper editing, Excel import, and paired PDF exports."""
import html
import hashlib
import io
import json
import zipfile
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Max
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from rest_framework.authentication import TokenAuthentication
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Exam, ExamQuestionPaper

HEADERS = ["Section", "Question", "Option A", "Option B", "Option C", "Option D", "Correct Option", "Marks"]
MAX_OMR_QUESTIONS = 50


def class_allowed(exam, class_name):
    return class_name in {str(value).replace("Class ", "").strip() for value in exam.allowed_classes}


def paper_data(paper):
    return {"id": paper.pk, "exam_id": paper.exam_id, "exam_name": paper.exam.name,
            "class_name": paper.class_name, "version": paper.version, "status": paper.status,
            "paper_code": paper.paper_code, "duration_minutes": paper.duration_minutes,
            "instructions": paper.instructions, "sections": paper.sections,
            "marks_per_question": str(paper.marks_per_question), "negative_marking": str(paper.negative_marking),
            "questions": paper.questions, "question_count": len(paper.questions),
            "total_marks": str(sum((Decimal(str(q["marks"])) for q in paper.questions), Decimal("0")))}


def validate_questions(rows):
    errors = []
    normalized = []
    if not isinstance(rows, list):
        return [], [{"row": 0, "error": "Questions must be a list."}]
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            errors.append({"row": number, "error": "Invalid question row."}); continue
        values = {key: str(row.get(key) or "").strip() for key in ("section", "question", "a", "b", "c", "d", "correct")}
        missing = [key for key in ("section", "question", "a", "b", "c", "d", "correct") if not values[key]]
        if missing:
            errors.append({"row": number, "error": "Missing: " + ", ".join(missing)}); continue
        values["correct"] = values["correct"].upper()
        if values["correct"] not in "ABCD" or len(values["correct"]) != 1:
            errors.append({"row": number, "error": "Correct Option must be A, B, C, or D."}); continue
        try:
            marks = Decimal(str(row.get("marks") or ""))
            if not marks.is_finite() or marks <= 0 or marks > 100 or marks.as_tuple().exponent < -2:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            errors.append({"row": number, "error": "Marks must be greater than 0 and at most 100, with up to two decimals."}); continue
        values["marks"] = str(marks)
        normalized.append(values)
    return normalized, errors


def parse_excel(file):
    if not file.name.lower().endswith(".xlsx") or file.size > 2 * 1024 * 1024:
        return [], [{"row": 0, "error": "Upload an .xlsx file up to 2 MB."}]
    try:
        book = load_workbook(file, read_only=True, data_only=True)
        sheet = book.active
        rows = sheet.iter_rows(values_only=True)
        if list(next(rows, ()))[:8] != HEADERS:
            return [], [{"row": 1, "error": "Excel columns do not match the template."}]
        entries = []
        for index, cells in enumerate(rows, 2):
            if index > 502:
                return [], [{"row": index, "error": "Import at most 500 questions."}]
            if not any(value is not None and str(value).strip() for value in cells[:8]):
                continue
            entries.append((index, dict(zip(("section", "question", "a", "b", "c", "d", "correct", "marks"), cells[:8]))))
        questions, errors = validate_questions([entry for _, entry in entries])
        for error in errors:
            error["row"] = entries[error["row"] - 1][0]
        return questions, errors
    except Exception:
        return [], [{"row": 0, "error": "The Excel file could not be read."}]


def pdf_html(paper, kind):
    questions = paper.questions
    count = len(questions)
    total = sum((Decimal(str(q["marks"])) for q in questions), Decimal("0"))
    esc = lambda value: html.escape(str(value))
    badge = '<span class="draft">DRAFT PREVIEW</span>' if paper.status == "draft" else ""
    head = f'<header><div><strong>HARPUR BELAHI PREMIER LEAGUE</strong><h1>{esc(paper.exam.name)}</h1><small>Class {esc(paper.class_name)} · {esc(kind.upper())}</small></div></header>'
    meta = f'<div class="meta"><span>Class {esc(paper.class_name)}</span><span>Paper Code: {esc(paper.paper_code)}</span><span>{count} Questions</span><span>{esc(total)} Marks</span><span>{paper.duration_minutes} Minutes</span></div>'
    css = """@page{size:A4;margin:10mm 11mm}body{font-family:'Nirmala UI','Mangal',sans-serif;color:#16283d;font-size:8.7pt}header{border:1px solid #253c53;border-radius:3mm;text-align:center;padding:3mm 2mm}header strong{display:block;font-size:9pt}header small{display:block;font-size:8pt;font-weight:bold}h1{font-size:17pt;margin:1mm 0;color:#12263d}.meta{display:flex;justify-content:space-between;gap:2mm;border-bottom:1px solid #8c99a8;padding:2mm;margin:2mm 0;font-size:8pt;font-weight:bold}.draft{position:fixed;top:45%;left:23%;transform:rotate(-25deg);font:bold 38pt Arial;color:rgba(190,50,50,.16)}.instructions{white-space:pre-line;margin:2mm 0 3mm;font-size:8pt;line-height:1.35}.questions{column-count:2;column-gap:6mm;column-rule:1px solid #cbd5e1}.section{break-inside:avoid;background:#eef1f4;border-top:1px solid #34485a;margin:2mm 0 1mm;padding:1mm 2mm;color:#12263d;font-weight:bold}.question{break-inside:avoid;margin:0 0 2mm;line-height:1.25;overflow-wrap:anywhere}.question .options{display:grid;grid-template-columns:1fr 1fr;gap:.4mm 2mm;padding-left:4mm;font-size:7.8pt}.fields{display:grid;grid-template-columns:1fr 1fr;gap:3mm 7mm;margin:6mm 0}.fields div{height:9mm;border-bottom:1px solid #66788b;font-weight:bold}.omr-note{border:1px solid #8c99a8;padding:2mm;font-size:8pt;line-height:1.4;margin:4mm 0}.bubble-groups{display:grid;grid-template-columns:repeat(3,1fr);gap:3mm}.bubble-group{border:1px solid #8c99a8;border-radius:2mm;padding:2mm}.bubble-group h2{text-align:center;font-size:8pt;margin:0 0 1mm;border-bottom:1px solid #cbd5e1;padding-bottom:1mm}.bubble-row{display:flex;align-items:center;height:7.2mm;white-space:nowrap}.bubble-row .n{width:8mm;font-weight:bold}.bubble{display:inline-flex;align-items:center;justify-content:center;width:5.5mm;height:5.5mm;border:1px solid #253c53;border-radius:50%;margin-right:2.5mm;font:7pt Arial}.signatures{display:grid;grid-template-columns:1fr 1fr;gap:6mm;margin-top:10mm}.signatures div{border-top:1px solid #66788b;padding-top:1mm;font-size:7pt}.key{display:grid;grid-template-columns:repeat(5,1fr);gap:2mm}.key div{border:1px solid #d7e0e7;padding:2mm}"""
    start = f'<!doctype html><html><head><meta charset="utf-8"><style>{css}</style></head><body>{badge}{head}{meta}'
    if kind == "Question Paper":
        blocks = []
        for title, iterator in groupby(enumerate(questions, 1), key=lambda item: item[1]["section"]):
            group = list(iterator)
            marks = sum((Decimal(str(q["marks"])) for _, q in group), Decimal("0"))
            blocks.append(f'<div class="section">{esc(title)} · Questions {group[0][0]:02d}–{group[-1][0]:02d} · {marks} Marks</div>')
            for index, q in group:
                options = "".join(f'<div>({letter}) {esc(q[letter.lower()])}</div>' for letter in "ABCD")
                blocks.append(f'<div class="question"><strong>{index:02d}. {esc(q["question"])}</strong><div class="options">{options}</div></div>')
        paper_style = '<style>@page{margin-top:16mm;margin-bottom:15mm;@top-center{content:"HBPL · QUESTION PAPER";font-size:8pt;font-weight:bold;color:#12263d}@bottom-center{content:"Question paper · Page " counter(page) " of " counter(pages);font-size:7pt;color:#526477}}@page:first{margin-top:10mm;@top-center{content:none}}</style>'
        scoring = f'Each correct answer earns {esc(paper.marks_per_question)} marks. Negative marking: {esc(paper.negative_marking)} marks per wrong answer. '
        return start + paper_style + f'<div class="instructions">{scoring}{esc(paper.instructions)}</div><div class="questions">{"".join(blocks)}</div></body></html>'
    if kind == "OMR Sheet":
        fields = '<div class="fields">' + "".join(f'<div>{label}: </div>' for label in ["Candidate Name", "Roll Number", "School Name", "Exam Centre"]) + '</div>'
        groups = [range(1, min(count, 17) + 1), range(18, min(count, 34) + 1), range(35, count + 1)]
        rows = ['<div class="bubble-group"><h2>QUESTIONS ' + (f'{group.start:02d}–{group.stop-1:02d}' if group.start < group.stop else '') + '</h2>' + "".join(f'<div class="bubble-row"><span class="n">{n:02d}</span>' + "".join(f'<span class="bubble">{letter}</span>' for letter in "ABCD") + '</div>' for n in group) + '</div>' for group in groups]
        return start + '<style>.bubble-row{height:8.6mm}.signatures{margin-top:11mm}.omr-footer{border-top:1px solid #66788b;margin-top:5mm;padding-top:1mm;font-size:7pt}</style>' + fields + '<p class="omr-note">Fill one bubble completely per question using a blue or black ballpoint pen.<br>Leave skipped questions blank. Keep the sheet flat and clean.<br><strong>Correct marking example</strong> ● ○ ○ ○</p><div class="bubble-groups">' + "".join(rows) + '</div><div class="signatures"><div>Candidate signature</div><div>Invigilator signature</div></div><div class="omr-footer">Class ' + esc(paper.class_name) + ' · OMR answer sheet</div></body></html>'
    return start + '<p>Staff answer key · keep confidential</p><div class="key">' + "".join(f'<div>{i:02d}. <strong>{q["correct"]}</strong></div>' for i, q in enumerate(questions, 1)) + '</div></body></html>'


def render_pdf(paper, kind):
    if not paper.questions:
        raise ValueError("Add questions before exporting.")
    if kind == "omr" and len(paper.questions) > MAX_OMR_QUESTIONS:
        raise ValueError(f"OMR layout supports up to {MAX_OMR_QUESTIONS} questions. Reduce the count before export.")
    from weasyprint import HTML
    title = {"paper": "Question Paper", "omr": "OMR Sheet", "key": "Answer Key"}[kind]
    return HTML(string=pdf_html(paper, title)).write_pdf()


def _pdf_cache_key(paper, kind):
    content = {
        "kind": kind, "exam": paper.exam.name, "slug": paper.exam.slug,
        "class": paper.class_name, "version": paper.version, "status": paper.status,
        "code": paper.paper_code, "duration": paper.duration_minutes,
        "instructions": paper.instructions, "sections": paper.sections,
        "marks": str(paper.marks_per_question), "negative": str(paper.negative_marking),
        "questions": paper.questions,
    }
    encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def cached_pdf(paper, kind):
    key = _pdf_cache_key(paper, kind)
    cache = paper.pdf_cache if isinstance(paper.pdf_cache, dict) else {}
    entry = cache.get(kind)
    if isinstance(entry, dict) and entry.get("key") == key and isinstance(entry.get("data"), str):
        try:
            return bytes.fromhex(entry["data"])
        except ValueError:
            pass

    data = render_pdf(paper, kind)
    # Avoid growing one database row without bound; PDFs can always be rebuilt.
    max_cache_bytes = 12 * 1024 * 1024
    if len(data) <= max_cache_bytes:
        cache[kind] = {"key": key, "data": data.hex()}
    else:
        cache.pop(kind, None)
    paper.pdf_cache = cache
    paper.save(update_fields=["pdf_cache"])
    return data


class StaffPapers(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request):
        exams = [{"id": e.pk, "name": e.name, "allowed_classes": e.allowed_classes} for e in Exam.objects.order_by("-created_at")]
        papers = [paper_data(p) for p in ExamQuestionPaper.objects.select_related("exam").all()]
        return Response({"exams": exams, "papers": papers})

    def post(self, request):
        exam = get_object_or_404(Exam, pk=request.data.get("exam_id"))
        class_name = str(request.data.get("class_name") or "").replace("Class ", "").strip()
        if not class_allowed(exam, class_name):
            return Response({"class_name": "Choose a class eligible for this exam."}, status=400)
        with transaction.atomic():
            latest = ExamQuestionPaper.objects.select_for_update().filter(exam=exam, class_name=class_name).order_by("-version").first()
            if latest and latest.status == "draft":
                return Response(paper_data(latest))
            paper = ExamQuestionPaper.objects.create(exam=exam, class_name=class_name, version=(latest.version + 1 if latest else 1),
                paper_code=(latest.paper_code if latest else f"{exam.code or exam.pk}-C{class_name}"),
                duration_minutes=(latest.duration_minutes if latest else 90), instructions=(latest.instructions if latest else ""),
                sections=(latest.sections if latest else []), marks_per_question=(latest.marks_per_question if latest else 2),
                negative_marking=(latest.negative_marking if latest else 0), questions=(latest.questions if latest else []), created_by=request.user)
        return Response(paper_data(paper), status=201)


class StaffPaperDetail(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request, pk):
        return Response(paper_data(get_object_or_404(ExamQuestionPaper.objects.select_related("exam"), pk=pk)))

    def put(self, request, pk):
        paper = get_object_or_404(ExamQuestionPaper.objects.select_related("exam"), pk=pk)
        if paper.status != "draft":
            return Response({"detail": "Finalized versions cannot be edited. Create a new draft."}, status=409)
        questions, errors = validate_questions(request.data.get("questions", []))
        if errors:
            return Response({"questions": errors}, status=400)
        try:
            duration = int(request.data.get("duration_minutes"))
            marks = Decimal(str(request.data.get("marks_per_question")))
            negative = Decimal(str(request.data.get("negative_marking")))
            if duration < 1 or duration > 600 or marks <= 0 or negative < 0 or negative > marks:
                raise ValueError
        except (ValueError, TypeError, InvalidOperation):
            return Response({"settings": "Use a duration of 1–600 minutes and valid nonnegative marking values."}, status=400)
        code = str(request.data.get("paper_code") or "").strip()
        if not code or len(code) > 60:
            return Response({"paper_code": "Enter a paper code up to 60 characters."}, status=400)
        paper.paper_code = code
        paper.duration_minutes = duration
        paper.marks_per_question = marks
        paper.negative_marking = negative
        paper.instructions = str(request.data.get("instructions") or "")
        paper.sections = list(dict.fromkeys(q["section"] for q in questions))
        paper.questions = questions
        paper.save()
        return Response(paper_data(paper))


class StaffPaperFinalize(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        with transaction.atomic():
            paper = get_object_or_404(ExamQuestionPaper.objects.select_for_update().select_related("exam"), pk=pk)
            if paper.status == "finalized":
                return Response(paper_data(paper))
            if not paper.questions or len(paper.questions) > MAX_OMR_QUESTIONS:
                return Response({"detail": f"Add 1–{MAX_OMR_QUESTIONS} valid questions before finalizing."}, status=400)
            paper.status = "finalized"
            paper.finalized_by = request.user
            paper.finalized_at = timezone.now()
            paper.save(update_fields=["status", "finalized_by", "finalized_at", "updated_at"])
        return Response(paper_data(paper))


class StaffPaperImport(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def post(self, request):
        if "file" not in request.FILES:
            return Response({"file": "Choose an Excel file."}, status=400)
        questions, errors = parse_excel(request.FILES["file"])
        return Response({"questions": questions, "errors": errors, "count": len(questions)})


class StaffPaperTemplate(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request):
        book = Workbook(); sheet = book.active; sheet.title = "Questions"; sheet.append(HEADERS)
        sheet.freeze_panes = "A2"
        for column, width in {"A": 18, "B": 55, "C": 28, "D": 28, "E": 28, "F": 28, "G": 18, "H": 12}.items():
            sheet.column_dimensions[column].width = width
        output = io.BytesIO(); book.save(output)
        response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="HBPL_question_import_template.xlsx"'
        return response


class StaffPaperPDF(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def get(self, request, pk, kind):
        if kind not in ("paper", "omr", "key"):
            return Response({"detail": "Unknown PDF type."}, status=404)
        paper = get_object_or_404(ExamQuestionPaper.objects.select_related("exam"), pk=pk)
        preview = request.query_params.get("preview")
        if kind == "key" and paper.status != "finalized":
            return Response({"detail": "Finalize the paper before downloading its confidential answer key."}, status=403)
        try:
            data = render_pdf(paper, kind) if preview else cached_pdf(paper, kind)
        except ValueError as error:
            return Response({"detail": str(error)}, status=400)
        filename = f"HBPL_{paper.exam.slug}_class-{paper.class_name}_v{paper.version}_{kind}.pdf"
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{filename}"' if preview else f'attachment; filename="{filename}"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store" if preview or paper.status == "draft" else "private, max-age=3600"
        response["X-PDF-Cache"] = "preview" if preview else "generated"
        return response


class StaffPaperZIP(APIView):
    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAdminUser]

    def post(self, request):
        exam = get_object_or_404(Exam, pk=request.data.get("exam_id"))
        classes = request.data.get("classes")
        if not isinstance(classes, list) or not classes:
            return Response({"classes": "Select at least one class."}, status=400)
        output = io.BytesIO(); skipped = []; included = []
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for class_name in dict.fromkeys(str(value).strip() for value in classes):
                if not class_allowed(exam, class_name):
                    skipped.append(f"Class {class_name}: not eligible for this exam"); continue
                paper = ExamQuestionPaper.objects.filter(exam=exam, class_name=class_name, status="finalized").order_by("-version").first()
                if not paper:
                    skipped.append(f"Class {class_name}: no finalized paper"); continue
                try:
                    pair = {kind: cached_pdf(paper, kind) for kind in ("paper", "omr")}
                    for kind, data in pair.items():
                        archive.writestr(f"Class_{class_name}/HBPL_{exam.slug}_class-{class_name}_v{paper.version}_{kind}.pdf", data)
                    included.append(class_name)
                except ValueError as error:
                    skipped.append(f"Class {class_name}: {error}")
            archive.writestr("manifest.txt", "Included: " + ", ".join(included) + "\nSkipped:\n" + "\n".join(skipped))
        if not included:
            return Response({"detail": "No selected class is ready.", "skipped": skipped}, status=400)
        response = HttpResponse(output.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="HBPL_{exam.slug}_question_papers_OMR.zip"'
        response["X-Skipped-Classes"] = str(len(skipped))
        return response
