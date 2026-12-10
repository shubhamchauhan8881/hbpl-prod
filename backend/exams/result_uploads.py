"""Validate and save staff marks with private OMR copies."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from openpyxl import load_workbook
from pypdf import PdfReader

from .models import ExamResult


MARKS_COLUMNS = (
    "Enrollment number", "Student name", "Class", "Total marks", "Obtained marks",
    "Rank", "Grade", "Pass", "Remarks",
)
SCORE_FIELDS = ("total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks")
MAX_PDF_BYTES = 25 * 1024 * 1024
MAX_EXCEL_BYTES = 5 * 1024 * 1024
MAX_ZIP_BYTES = 100 * 1024 * 1024
MAX_BATCH_FILES = 500


def score_snapshot(result):
    return {
        "total_marks": str(result.total_marks) if result and result.total_marks is not None else None,
        "obtained_marks": str(result.obtained_marks) if result and result.obtained_marks is not None else None,
        "rank": result.rank if result else None,
        "grade": result.grade if result else "",
        "is_pass": result.is_pass if result else None,
        "remarks": result.remarks if result else "",
    }


def validate_score(values, base=None, require_marks=False):
    score = dict(base or score_snapshot(None))
    score.update({key: values[key] for key in SCORE_FIELDS if key in values})
    errors = []
    for key in ("total_marks", "obtained_marks"):
        raw = score[key]
        if raw in (None, ""):
            score[key] = None
            if require_marks:
                errors.append(f"{key.replace('_', ' ').title()} is required.")
            continue
        try:
            number = Decimal(str(raw))
            if not number.is_finite() or number < 0 or number >= 1000000 or number.as_tuple().exponent < -2:
                raise InvalidOperation
            score[key] = str(number.quantize(Decimal("0.01")))
        except (InvalidOperation, ValueError):
            errors.append(f"{key.replace('_', ' ').title()} must be a non-negative number with at most 2 decimals.")
    if score["total_marks"] is not None and score["obtained_marks"] is not None:
        if Decimal(score["obtained_marks"]) > Decimal(score["total_marks"]):
            errors.append("Obtained marks cannot exceed total marks.")
    raw_rank = score["rank"]
    if raw_rank in (None, ""):
        score["rank"] = None
    else:
        try:
            rank = int(str(raw_rank))
            if rank < 1 or str(rank) != str(raw_rank).strip():
                raise ValueError
            score["rank"] = rank
        except ValueError:
            errors.append("Rank must be a positive whole number.")
    score["grade"] = str(score["grade"] or "").strip()
    score["remarks"] = str(score["remarks"] or "").strip()
    if len(score["grade"]) > 10:
        errors.append("Grade must be 10 characters or fewer.")
    if len(score["remarks"]) > 1000:
        errors.append("Remarks must be 1000 characters or fewer.")
    raw_pass = score["is_pass"]
    if raw_pass in (None, ""):
        score["is_pass"] = None
    elif str(raw_pass).strip().casefold() in {"true", "yes", "pass", "1"}:
        score["is_pass"] = True
    elif str(raw_pass).strip().casefold() in {"false", "no", "fail", "0"}:
        score["is_pass"] = False
    else:
        errors.append("Pass must be Yes, No, or blank.")
    return score, errors


def validate_pdf_bytes(name, data):
    if Path(name).suffix.lower() != ".pdf":
        raise ValueError("OMR copy must be a PDF.")
    if not data or len(data) > MAX_PDF_BYTES:
        raise ValueError("OMR PDF must be nonempty and 25 MB or smaller.")
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) < 1:
            raise ValueError("PDF is encrypted or has no pages.")
        _ = reader.pages[0].mediabox
    except Exception as exc:
        raise ValueError("OMR PDF cannot be read.") from exc
    return data


def read_uploaded_pdfs(files):
    if len(files) > MAX_BATCH_FILES:
        return {}, [{"file": "Batch", "error": "At most 500 PDFs are allowed."}]
    pdfs, errors = {}, []
    sources = []
    if len(files) == 1 and Path(files[0].name).suffix.lower() == ".zip":
        uploaded = files[0]
        if uploaded.size > MAX_ZIP_BYTES:
            return {}, [{"file": uploaded.name, "error": "ZIP must be 100 MB or smaller."}]
        try:
            with ZipFile(uploaded) as archive:
                entries = [item for item in archive.infolist() if not item.is_dir()]
                if len(entries) > MAX_BATCH_FILES or sum(item.file_size for item in entries) > 200 * 1024 * 1024:
                    raise ValueError("ZIP contains too many or oversized files.")
                for item in entries:
                    if item.filename != Path(item.filename).name or item.flag_bits & 1 or item.file_size > MAX_PDF_BYTES:
                        errors.append({"file": item.filename, "error": "Unsafe, encrypted, or oversized ZIP entry."})
                        continue
                    sources.append((item.filename, archive.read(item)))
        except Exception as exc:
            return {}, [{"file": uploaded.name, "error": f"ZIP cannot be read ({type(exc).__name__})."}]
    else:
        for uploaded in files:
            if uploaded.size > MAX_PDF_BYTES:
                errors.append({"file": uploaded.name, "error": "OMR PDF must be 25 MB or smaller."})
                continue
            sources.append((uploaded.name, uploaded.read()))
    for name, data in sources:
        enrollment = Path(name).stem.strip().casefold()
        if not enrollment or enrollment in pdfs:
            errors.append({"file": name, "error": "Duplicate or missing enrollment filename."})
            continue
        try:
            pdfs[enrollment] = (name, validate_pdf_bytes(name, data))
        except ValueError as exc:
            errors.append({"file": name, "error": str(exc)})
    return pdfs, errors


def read_marks_workbook(uploaded):
    if not uploaded or Path(uploaded.name).suffix.lower() != ".xlsx" or uploaded.size > MAX_EXCEL_BYTES:
        raise ValueError("Choose an .xlsx marks file no larger than 5 MB.")
    try:
        workbook = load_workbook(uploaded, read_only=True, data_only=False)
        rows = workbook.active.iter_rows(values_only=False)
        if tuple(cell.value for cell in next(rows, ()))[:len(MARKS_COLUMNS)] != MARKS_COLUMNS:
            raise ValueError("Excel columns do not match the downloaded template.")
        output = []
        for row_number, cells in enumerate(rows, 2):
            row = tuple(cell.value for cell in cells)
            if not any(value not in (None, "") for value in row):
                continue
            if len(output) >= MAX_BATCH_FILES:
                raise ValueError("Batch may contain at most 500 students.")
            if any(cell.data_type == "f" for cell in cells[:len(MARKS_COLUMNS)]):
                output.append((row_number, row, ["Excel formulas are not allowed."]))
            else:
                output.append((row_number, row, []))
        workbook.close()
        return output
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Excel file cannot be read.") from exc


def _same_file(field, data):
    if not field:
        return False
    try:
        with field.open("rb") as source:
            return sha256(source.read()).digest() == sha256(data).digest()
    except OSError:
        return False


def _assign_score(result, score):
    for key in SCORE_FIELDS:
        value = score[key]
        setattr(result, key, Decimal(value) if key in {"total_marks", "obtained_marks"} and value is not None else value)
    total = result.total_marks
    obtained = result.obtained_marks
    result.percentage = (obtained * 100 / total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if total and obtained is not None else None


def save_marks_omr(application, values, pdf_data, pdf_name, user, require_marks=False):
    if application.status != application.Status.APPROVED:
        raise ValueError("Only approved enrollments can receive results.")
    new_file = None
    old_file = None
    try:
        with transaction.atomic():
            result, _ = ExamResult.objects.select_for_update().get_or_create(
                application=application,
                defaults={"exam": application.exam, "roll_number": application.application_number or ""},
            )
            base = result.pending_data if application.results_published and result.pending_data else score_snapshot(result)
            score, errors = validate_score(values, base, require_marks=require_marks)
            if errors:
                raise ValueError(" ".join(errors))
            if pdf_data is not None:
                validate_pdf_bytes(pdf_name, pdf_data)
            target_field = "pending_omr_file" if application.results_published else "omr_file"
            current_file = getattr(result, target_field)
            if pdf_data is not None and not _same_file(current_file, pdf_data) and not (application.results_published and not current_file and _same_file(result.omr_file, pdf_data)):
                old_file = (current_file.storage, current_file.name) if current_file else None
                getattr(result, target_field).save(f"{application.pk}-omr.pdf", ContentFile(pdf_data), save=False)
                new_file = (getattr(result, target_field).storage, getattr(result, target_field).name)
            if application.results_published:
                if score != score_snapshot(result) or result.pending_omr_file:
                    result.pending_data = score
                    result.pending_uploaded_by = user
                    result.pending_updated_at = timezone.now()
                else:
                    result.pending_data = {}
                    result.pending_uploaded_by = None
                    result.pending_updated_at = None
            else:
                marks_changed = score != score_snapshot(result)
                _assign_score(result, score)
                if marks_changed:
                    result.marks_updated_by = user
                    result.marks_updated_at = timezone.now()
                if pdf_data is not None:
                    result.omr_uploaded_by = user
                    result.omr_uploaded_at = timezone.now()
                    result.copy_status = ExamResult.CopyStatus.UPLOADED
            result.save()
            if old_file and new_file:
                transaction.on_commit(lambda: old_file[0].delete(old_file[1]))
            return result
    except Exception:
        if new_file:
            new_file[0].delete(new_file[1])
        raise


def publish_staged_result(result):
    if not result.pending_data and not result.pending_omr_file:
        return False
    old_file = (result.omr_file.storage, result.omr_file.name) if result.omr_file else None
    if result.pending_data:
        marks_changed = result.pending_data != score_snapshot(result)
        _assign_score(result, result.pending_data)
        if marks_changed:
            result.marks_updated_by = result.pending_uploaded_by
            result.marks_updated_at = timezone.now()
    if result.pending_omr_file:
        result.omr_file = result.pending_omr_file.name
        result.omr_uploaded_by = result.pending_uploaded_by
        result.omr_uploaded_at = timezone.now()
        result.copy_status = ExamResult.CopyStatus.UPLOADED
        result.pending_omr_file = None
    result.pending_data = {}
    result.pending_uploaded_by = None
    result.pending_updated_at = None
    result.save()
    if old_file and result.omr_file and old_file[1] != result.omr_file.name:
        transaction.on_commit(lambda: old_file[0].delete(old_file[1]))
    return True
