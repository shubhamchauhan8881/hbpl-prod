"use client";

import { useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import {
  downloadMarksOMRTemplate, fetchApplicationMarksOMR, MarksOMRDetails, MarksOMRPreview,
  MarksOMRSaveSummary, ManagedExam, saveApplicationMarksOMR, StudentApplication,
  uploadMarksOMRBatch,
} from "@/src/lib/exams-api";

const input = "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-[12px]";
const markKeys = ["total_marks", "obtained_marks", "rank", "grade", "is_pass", "remarks"] as const;
type MarkKey = typeof markKeys[number];

function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = filename; link.click();
  URL.revokeObjectURL(url);
}

function errorReport(preview: MarksOMRPreview) {
  const safe = (value: string) => {
    const escaped = /^[=+\-@]/.test(value) ? `'${value}` : value;
    return `"${escaped.replaceAll('"', '""')}"`;
  };
  const rows = [["Row", "Enrollment number", "Student", "PDF", "Errors"],
    ...preview.rows.filter((row) => row.errors.length).map((row) => [String(row.row), row.enrollment_number, row.student_name, row.pdf_name, row.errors.join("; ")]),
    ...preview.file_errors.map((item) => ["", "", "", item.file, item.error])];
  download(new Blob(["\uFEFF", rows.map((row) => row.map(safe).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }), "marks-omr-errors.csv");
}

export default function MarksOMRUpload({ exams, classes, initialExamId, initialClass, school, application, onClose, onSaved }: {
  exams: ManagedExam[];
  classes: string[];
  initialExamId: string;
  initialClass: string;
  school: string;
  application: StudentApplication | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [examId, setExamId] = useState(initialExamId);
  const [className, setClassName] = useState(initialClass);
  const [workbook, setWorkbook] = useState<File | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<MarksOMRPreview | null>(null);
  const [details, setDetails] = useState<MarksOMRDetails | null>(null);
  const [marks, setMarks] = useState<Record<MarkKey, string>>({ total_marks: "", obtained_marks: "", rank: "", grade: "", is_pass: "", remarks: "" });
  const [original, setOriginal] = useState<Record<MarkKey, string>>({ total_marks: "", obtained_marks: "", rank: "", grade: "", is_pass: "", remarks: "" });
  const [singleFile, setSingleFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!application) return;
    fetchApplicationMarksOMR(token(), application.id).then((item) => {
      const source = { ...item.marks, ...item.pending_marks };
      const values = {
        total_marks: source.total_marks ?? "", obtained_marks: source.obtained_marks ?? "",
        rank: source.rank == null ? "" : String(source.rank), grade: source.grade ?? "",
        is_pass: source.is_pass == null ? "" : String(source.is_pass), remarks: source.remarks ?? "",
      };
      setDetails(item); setMarks(values); setOriginal(values);
    }).catch((err) => setError(err instanceof Error ? err.message : "Unable to load marks."));
  }, [application]);

  const scope = { examId: Number(examId), className, school };
  const selectedExam = exams.find((exam) => exam.id === Number(examId));
  const classChoices = Array.from(new Set([...Array.from({ length: 12 }, (_, index) => String(index + 1)), ...classes]));

  async function template() {
    if (!examId || !className) { setError("Select an exam and class first."); return; }
    setBusy(true); setError("");
    try { download(await downloadMarksOMRTemplate(token(), scope.examId, className, school), "hbpl-marks-omr-template.xlsx"); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to download the template."); }
    finally { setBusy(false); }
  }

  async function runBatch(mode: "preview" | "save") {
    if (!examId || !className || !workbook || !files.length) { setError("Select an exam, class, Excel file, and OMR PDFs or ZIP."); return; }
    if (mode === "save" && preview?.rows.some((row) => row.status === "ready" && row.replaces_pdf)
      && !window.confirm("This batch will replace existing OMR PDFs for matching students. Continue?")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await uploadMarksOMRBatch(token(), scope, workbook, files, mode);
      if (mode === "preview") setPreview(result as MarksOMRPreview);
      else {
        const summary = result as MarksOMRSaveSummary;
        setNotice(`${summary.saved} saved, ${summary.staged} staged for publication, ${summary.failed.length} row(s) failed, ${summary.file_errors.length} file issue(s).`);
        if (summary.failed.length || summary.file_errors.length) setError([
          ...summary.failed.map((row) => `${row.enrollment_number || `Row ${row.row}`}: ${row.errors.join("; ")}`),
          ...summary.file_errors.map((item) => `${item.file}: ${item.error}`),
        ].join(" | "));
        onSaved();
      }
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to process the batch."); }
    finally { setBusy(false); }
  }

  async function saveIndividual() {
    if (!application || !details) return;
    const changed = Object.fromEntries(markKeys.filter((key) => marks[key] !== original[key]).map((key) => [key, marks[key]]));
    if (!Object.keys(changed).length && !singleFile) { setError("Change marks or choose an OMR PDF."); return; }
    const replacing = Boolean(singleFile && (details.omr_filename || details.pending_omr_filename));
    if (replacing && !window.confirm("Replace the existing OMR PDF for this enrollment?")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await saveApplicationMarksOMR(token(), application.id, changed, singleFile, replacing);
      setNotice(result.staged ? "Correction staged. Publish results to release it to the student." : "Marks and OMR saved. Publish results when ready.");
      setSingleFile(null); setOriginal(marks); onSaved();
      setDetails(await fetchApplicationMarksOMR(token(), application.id));
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to save marks and OMR."); }
    finally { setBusy(false); }
  }

  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4" role="dialog" aria-modal="true" aria-label={application ? "Upload or edit marks and OMR" : "Bulk upload marks and OMR"}>
    <div className="max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-2xl bg-white p-5 shadow-xl">
      <div className="mb-4 flex items-start justify-between gap-4"><div><h2 className="text-xl font-bold text-slate-900">{application ? "Upload / Edit Marks & OMR" : "Upload Marks & OMR"}</h2><p className="mt-1 text-xs text-slate-500">{application ? "Update this enrollment; published changes wait for staff publication." : "Preview every match and error before saving the batch."}</p></div><button type="button" onClick={onClose} className="rounded border px-3 py-1 text-sm">Close</button></div>
      {error && <p role="alert" className="mb-3 rounded bg-red-50 p-3 text-xs text-red-700">{error}</p>}
      {notice && <p role="status" className="mb-3 rounded bg-green-50 p-3 text-xs text-green-800">{notice}</p>}
      {application ? <>
        <p className="mb-4 rounded bg-slate-50 p-3 text-xs"><strong>{details?.student_name ?? application.full_name}</strong> | {details?.enrollment_number ?? application.application_number} | {details?.exam ?? application.exam.name} | Class {details?.class_name ?? application.class_name}</p>
        <div className="grid gap-3 sm:grid-cols-3">{(["total_marks", "obtained_marks", "rank", "grade"] as const).map((key) => <label key={key} className="text-xs font-semibold">{key.replaceAll("_", " ")}<input className={`${input} mt-1`} type={key === "grade" ? "text" : "number"} min={key === "rank" ? "1" : "0"} step={key === "rank" ? "1" : "0.01"} value={marks[key]} onChange={(event) => setMarks({ ...marks, [key]: event.target.value })}/></label>)}<label className="text-xs font-semibold">Pass<select className={`${input} mt-1`} value={marks.is_pass} onChange={(event) => setMarks({ ...marks, is_pass: event.target.value })}><option value="">Not set</option><option value="true">Yes</option><option value="false">No</option></select></label><label className="text-xs font-semibold">Remarks<input className={`${input} mt-1`} value={marks.remarks} onChange={(event) => setMarks({ ...marks, remarks: event.target.value })}/></label></div>
        <div className="mt-4 rounded border p-3 text-xs"><p>Current OMR: {details?.omr_filename ?? "None"}{details?.pending_omr_filename ? ` | Pending replacement: ${details.pending_omr_filename}` : ""}</p><input type="file" accept=".pdf,application/pdf" className="mt-3" onChange={(event) => setSingleFile(event.target.files?.[0] ?? null)}/></div>
        <button type="button" disabled={busy || !details} onClick={() => void saveIndividual()} className="mt-4 rounded bg-primary px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{busy ? "Saving..." : "Save marks & OMR"}</button>
      </> : <>
        <div className="grid gap-3 sm:grid-cols-3"><label className="text-xs font-semibold">Exam<select className={`${input} mt-1`} value={examId} onChange={(event) => { setExamId(event.target.value); setPreview(null); }}><option value="">Select exam</option>{exams.map((exam) => <option key={exam.id} value={exam.id}>{exam.name}</option>)}</select></label><label className="text-xs font-semibold">Class<select className={`${input} mt-1`} value={className} onChange={(event) => { setClassName(event.target.value); setPreview(null); }}><option value="">Select class</option>{classChoices.map((value) => <option key={value} value={value}>{value}</option>)}</select></label><div className="rounded border bg-slate-50 p-3 text-xs"><strong>Upload scope</strong><p className="mt-1">{selectedExam?.name ?? "Select exam"} | Class {className || "—"} | {school ? `School: ${school}` : "All schools"}</p></div></div>
        <button type="button" disabled={busy || !examId || !className} onClick={() => void template()} className="mt-4 rounded border px-4 py-2 text-xs font-semibold disabled:opacity-50">Download Excel template</button>
        <div className="mt-4 grid gap-3 sm:grid-cols-2"><label className="text-xs font-semibold">Completed Excel (.xlsx)<input className="mt-2 block w-full" type="file" accept=".xlsx" onChange={(event) => { setWorkbook(event.target.files?.[0] ?? null); setPreview(null); }}/></label><label className="text-xs font-semibold">OMR PDFs or one ZIP<input className="mt-2 block w-full" type="file" accept=".pdf,.zip,application/pdf,application/zip" multiple onChange={(event) => { setFiles(Array.from(event.target.files ?? [])); setPreview(null); }}/></label></div>
        <div className="mt-4 flex gap-2"><button type="button" disabled={busy} onClick={() => void runBatch("preview")} className="rounded bg-slate-900 px-4 py-2 text-xs font-bold text-white disabled:opacity-50">{busy ? "Checking..." : "Preview batch"}</button>{preview && <button type="button" disabled={busy || !preview.ready} onClick={() => void runBatch("save")} className="rounded bg-primary px-4 py-2 text-xs font-bold text-white disabled:opacity-50">Save {preview.ready} valid record(s)</button>}{preview && (preview.invalid > 0) && <button type="button" onClick={() => errorReport(preview)} className="rounded border px-4 py-2 text-xs font-semibold">Download error report</button>}</div>
        {preview && <div className="mt-4"><p className="mb-2 text-xs font-semibold">{preview.ready} ready | {preview.invalid} errors</p><div className="max-h-72 overflow-auto rounded border"><table className="w-full text-left text-xs"><thead className="bg-slate-50"><tr>{["Row", "Enrollment", "Student", "Class", "Marks", "PDF", "Status"].map((name) => <th key={name} className="p-2">{name}</th>)}</tr></thead><tbody>{preview.rows.map((row) => <tr key={row.row} className="border-t align-top"><td className="p-2">{row.row}</td><td className="p-2">{row.enrollment_number}</td><td className="p-2">{row.student_name || "—"}</td><td className="p-2">{row.class_name || "—"}</td><td className="p-2">{row.marks.obtained_marks ?? "—"} / {row.marks.total_marks ?? "—"}</td><td className="p-2">{row.pdf_name || "Missing"}{row.replaces_pdf ? " (replaces existing)" : ""}</td><td className={`p-2 ${row.errors.length ? "text-red-700" : "text-green-700"}`}>{row.errors.length ? row.errors.join("; ") : "Ready"}</td></tr>)}</tbody></table></div>{preview.file_errors.length > 0 && <ul className="mt-2 text-xs text-red-700">{preview.file_errors.map((item, index) => <li key={`${item.file}-${index}`}>{item.file}: {item.error}</li>)}</ul>}</div>}
      </>}
    </div>
  </div>;
}

