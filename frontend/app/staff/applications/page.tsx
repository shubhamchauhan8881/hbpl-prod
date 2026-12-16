"use client";

import { useEffect, useRef, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import MarksOMRUpload from "./MarksOMRUpload";
import { assignStaffApplicationCentre, autoAssignStaffApplicationCentres, ExamCentre, exportStaffApplications, fetchStaffApplicationFilterOptions, fetchStaffApplicationPage, fetchStaffExamCentres, fetchStaffExams, ManagedExam, publishStaffApplications, regenerateStaffApplicationAdmitCard, StudentApplication, transitionStaffApplication } from "@/src/lib/exams-api";

const transitions = [
  { status: "under_review", label: "Start review" }, { status: "correction_required", label: "Request correction" },
  { status: "approved", label: "Approve" }, { status: "rejected", label: "Reject" },
];

export default function StaffApplicationsPage() {
  const [applications, setApplications] = useState<StudentApplication[]>([]);
  const [centres, setCentres] = useState<ExamCentre[]>([]);
  const [exams, setExams] = useState<ManagedExam[]>([]);
  const [examId, setExamId] = useState("");
  const [status, setStatus] = useState("");
  const [className, setClassName] = useState("");
  const [school, setSchool] = useState("");
  const [search, setSearch] = useState("");
  const [options, setOptions] = useState<{ classes: string[]; schools: string[] }>({ classes: [], schools: [] });
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<number | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadApplication, setUploadApplication] = useState<StudentApplication | null>(null);
  const requestId = useRef(0);

  function filterQuery(includeClassAndSchool = true) {
    const query = new URLSearchParams();
    if (examId) query.set("exam", examId);
    if (status) query.set("status", status);
    if (search.trim()) query.set("search", search.trim());
    if (includeClassAndSchool && className) query.set("class", className);
    if (includeClassAndSchool && school.trim()) query.set("school", school.trim());
    return query;
  }

  async function load(nextPage = page) {
    const currentRequest = ++requestId.current;
    setSelected(new Set());
    setLoading(true);
    try {
      const query = filterQuery(); query.set("page", String(nextPage));
      const [result, available] = await Promise.all([
        fetchStaffApplicationPage(token(), `?${query}`),
        fetchStaffApplicationFilterOptions(token(), `?${filterQuery(false)}`),
      ]);
      if (currentRequest !== requestId.current) return;
      setApplications(result.results); setTotal(result.count); setPage(nextPage); setOptions(available); setError("");
    } catch (err) { if (currentRequest === requestId.current) setError(err instanceof Error ? err.message : "Unable to load applications."); }
    finally { if (currentRequest === requestId.current) setLoading(false); }
  }

  useEffect(() => { const timer = window.setTimeout(() => void load(1), search || school ? 250 : 0); return () => window.clearTimeout(timer); }, [examId, status, className, school, search]);
  useEffect(() => { void Promise.all([fetchStaffExamCentres(token()), fetchStaffExams(token())]).then(([items, availableExams]) => { setCentres(items); setExams(availableExams); }).catch(() => setError("Unable to load exam setup.")); }, []);

  const approved = applications.filter((item) => item.status === "approved");
  const selectedApplications = approved.filter((item) => selected.has(item.id));
  const toggle = (id: number) => setSelected((current) => { const next = new Set(current); next.has(id) ? next.delete(id) : next.add(id); return next; });

  async function transition(application: StudentApplication, nextStatus: string) {
    const note = window.prompt(nextStatus === "correction_required" ? "Tell the student what to correct:" : "Optional review note:", "");
    if (note === null) return;
    setBusy(application.id); setError("");
    try { await transitionStaffApplication(token(), application.id, nextStatus, note); await load(); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to update application."); }
    finally { setBusy(null); }
  }
  async function assignCentre(application: StudentApplication, centreId: string) {
    setBusy(application.id); setError("");
    try { const updated = await assignStaffApplicationCentre(token(), application.id, centreId ? Number(centreId) : null); setApplications((items) => items.map((item) => item.id === updated.id ? updated : item)); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to assign centre."); }
    finally { setBusy(null); }
  }
  async function regenerateAdmitCard(application: StudentApplication) {
    if (!window.confirm(`Regenerate the admit card for ${application.full_name}? The newly generated PDF will replace the current file.`)) return;
    setBusy(application.id); setError(""); setNotice("");
    try {
      const updated = await regenerateStaffApplicationAdmitCard(token(), application.id);
      setApplications((items) => items.map((item) => item.id === updated.id ? updated : item));
      setNotice(`Admit card regenerated for ${application.application_number ?? application.full_name}.`);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to regenerate admit card."); }
    finally { setBusy(null); }
  }
  async function publish(document: "admit_card" | "results", applicationIds?: number[]) {
    if (!applicationIds?.length && !examId) { setError("Select an exam before publishing for all students."); return; }
    const target = applicationIds?.length ? `${applicationIds.length} selected student(s)` : "all eligible students for this exam matching the current filters";
    if (!window.confirm(`Publish ${document.replace("_", " ")} for ${target}?`)) return;
    setPublishing(true); setError(""); setNotice("");
    try {
      const result = await publishStaffApplications(token(), { document, ...(applicationIds?.length ? { application_ids: applicationIds } : { exam_id: Number(examId) }), class: className, school, status, search });
      setNotice(document === "admit_card"
        ? `${result.published} card(s) newly published; ${result.already_published ?? 0} already published; ${result.email_queued ?? 0} email(s) queued; ${result.email_missing ?? 0} without an email address; ${result.generation_failed ?? 0} PDF generation failure(s); ${result.skipped} skipped (centre missing).`
        : `${result.published} result(s) published; ${result.corrected ?? 0} correction(s) released.${result.skipped ? ` ${result.skipped} skipped.` : ""}`); await load();
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to publish."); }
    finally { setPublishing(false); }
  }
  async function autoAssign() {
    if (!examId) { setError("Select an exam before auto-assigning centres."); return; }
    setPublishing(true); setError("");
    try { const result = await autoAssignStaffApplicationCentres(token(), Number(examId)); setNotice(`${result.assigned} assigned. ${result.unassigned} remain unassigned.`); await load(); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to auto-assign centres."); }
    finally { setPublishing(false); }
  }

  async function exportExcel() {
    setExporting(true); setError("");
    try {
      const blob = await exportStaffApplications(token(), `?${filterQuery()}`);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url; link.download = "hbpl-applications.xlsx"; link.click();
      URL.revokeObjectURL(url);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to export applications."); }
    finally { setExporting(false); }
  }

  return <div className="mx-auto max-w-7xl">
    <div className="mb-6"><h1 className="font-heading text-[26px] font-extrabold text-primary">Applications</h1><p className="mt-1 text-[13px] text-text-muted">Approve students, assign centres, then publish documents per enrollment.</p></div>
    {(error || notice) && <div className={`mb-4 rounded-xl px-4 py-3 text-[12px] ${error ? "border border-red-200 bg-red-50 text-red-700" : "border border-emerald-200 bg-emerald-50 text-emerald-800"}`}>{error || notice}</div>}
    <div className="mb-4 flex flex-wrap gap-3 rounded-2xl border border-slate-200 bg-white p-4">
      <select aria-label="Exam" value={examId} onChange={(event) => { setSelected(new Set()); setExamId(event.target.value); }} className="min-w-52 rounded-lg border border-slate-200 px-3 py-2 text-[12px]"><option value="">All exams</option>{exams.map((exam) => <option key={exam.id} value={exam.id}>{exam.name}</option>)}</select>
      <select aria-label="Review status" value={status} onChange={(event) => { setSelected(new Set()); setStatus(event.target.value); }} className="rounded-lg border border-slate-200 px-3 py-2 text-[12px]"><option value="">All statuses</option>{["submitted", "under_review", "correction_required", "resubmitted", "approved", "rejected"].map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select>
      <select aria-label="Class" value={className} onChange={(event) => { setSelected(new Set()); setClassName(event.target.value); }} className="rounded-lg border border-slate-200 px-3 py-2 text-[12px]"><option value="">All classes</option>{options.classes.map((value) => <option key={value} value={value}>{value}</option>)}</select>
      <input aria-label="School" list="staff-application-schools" value={school} onChange={(event) => { setSelected(new Set()); setSchool(event.target.value); }} placeholder="All schools" className="min-w-48 rounded-lg border border-slate-200 px-3 py-2 text-[12px]"/><datalist id="staff-application-schools">{options.schools.map((value) => <option key={value} value={value}/>)}</datalist>
      <input aria-label="Search students" value={search} onChange={(event) => { setSelected(new Set()); setSearch(event.target.value); }} placeholder="Search student, enrollment, email" className="min-w-56 flex-1 rounded-lg border border-slate-200 px-3 py-2 text-[12px]"/>
      <button type="button" onClick={() => void load(1)} className="rounded-lg bg-slate-900 px-4 py-2 text-[12px] font-semibold text-white">Search</button>
      <button type="button" disabled={exporting} onClick={() => void exportExcel()} className="rounded-lg border border-slate-300 px-4 py-2 text-[12px] font-semibold text-slate-800 disabled:opacity-50">{exporting ? "Exporting..." : "Export to Excel"}</button>
    </div>
    <div className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white p-3"><button disabled={publishing || !examId} onClick={() => void publish("admit_card")} className="rounded-lg bg-primary px-3 py-2 text-[11px] font-bold text-white disabled:opacity-40">Publish all admit cards</button><button disabled={publishing || !examId} onClick={() => void publish("results")} className="rounded-lg bg-emerald-700 px-3 py-2 text-[11px] font-bold text-white disabled:opacity-40">Publish all results</button><button disabled={publishing || !selectedApplications.length} onClick={() => void publish("admit_card", selectedApplications.map((item) => item.id))} className="rounded-lg border border-slate-200 px-3 py-2 text-[11px] font-semibold disabled:opacity-40">Publish selected cards ({selectedApplications.length})</button><button disabled={publishing || !selectedApplications.length} onClick={() => void publish("results", selectedApplications.map((item) => item.id))} className="rounded-lg border border-slate-200 px-3 py-2 text-[11px] font-semibold disabled:opacity-40">Publish selected results</button><button disabled={publishing || !examId} onClick={() => void autoAssign()} className="ml-auto rounded-lg border border-slate-200 px-3 py-2 text-[11px] font-semibold disabled:opacity-40">Auto-assign centres</button></div>
    <div className="mb-3"><button type="button" onClick={() => { setUploadApplication(null); setUploadOpen(true); }} className="rounded-lg bg-[#a36d17] px-4 py-2 text-[12px] font-bold text-white">Upload Marks &amp; OMR</button></div>
    <p className="mb-2 text-[12px] text-slate-600">{total} matching application{total === 1 ? "" : "s"}</p>
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">{loading ? <div className="p-10 text-center text-[13px] text-slate-400">Loading applications…</div> : !applications.length ? <div className="p-10 text-center text-[13px] text-slate-400">No applications found.</div> : <div className="overflow-x-auto"><table className="w-full min-w-[1100px] text-left text-[11px]"><thead className="bg-slate-50 text-[10px] uppercase tracking-wider text-slate-400"><tr><th className="px-3 py-3"><input type="checkbox" aria-label="Select all approved applications" checked={approved.length > 0 && selectedApplications.length === approved.length} onChange={() => setSelected(selectedApplications.length === approved.length ? new Set() : new Set(approved.map((item) => item.id)))}/></th><th className="px-3 py-3">Enrollment / student</th><th className="px-3 py-3">Class</th><th className="px-3 py-3">School</th><th className="px-3 py-3">Exam</th><th className="px-3 py-3">Centre</th><th className="px-3 py-3">Publication</th><th className="px-3 py-3">Review</th></tr></thead><tbody className="divide-y divide-slate-100">{applications.map((application) => { const actions = application.status === "under_review" ? transitions.slice(1) : ["submitted", "resubmitted", "correction_required"].includes(application.status) ? transitions.filter((item) => item.status === "under_review" || item.status === "rejected") : []; const cardStatus = application.admit_card_generation_status ?? (application.admit_card_published ? "needs_generation" : "not_published"); const emailStatus = application.admit_card_email_status ?? "not_queued"; return <tr key={application.id} className="align-top"><td className="px-3 py-4"><input type="checkbox" aria-label={`Select ${application.full_name}`} disabled={application.status !== "approved"} checked={selected.has(application.id)} onChange={() => toggle(application.id)}/></td><td className="px-3 py-4"><strong>{application.full_name}</strong><span className="mt-1 block text-slate-400">{application.application_number ?? `Draft #${application.id}`} · {application.email}</span></td><td className="px-3 py-4">{application.class_name || "?"}</td><td className="px-3 py-4">{application.school_name || "?"}</td><td className="px-3 py-4">{application.exam.name}<span className="mt-1 block text-slate-400">{application.exam.session?.name ?? "No session"}</span></td><td className="px-3 py-4"><select disabled={busy === application.id} value={application.centre?.id ?? ""} onChange={(event) => void assignCentre(application, event.target.value)} className="max-w-48 rounded-lg border border-slate-200 px-2 py-2"><option value="">Unassigned</option>{centres.filter((centre) => centre.is_active || centre.id === application.centre?.id).filter((centre) => application.exam.centre_ids.includes(centre.id)).map((centre) => <option key={centre.id} value={centre.id}>{centre.name}</option>)}</select></td><td className="px-3 py-4"><span className={`rounded-full px-2 py-1 ${application.admit_card_published ? "bg-blue-50 text-blue-700" : "bg-slate-100 text-slate-500"}`}>Card {application.admit_card_published ? "published" : "hidden"}</span><span className={`ml-1 rounded-full px-2 py-1 ${application.results_published ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>Result {application.results_published ? "published" : "hidden"}</span><span className="mt-2 block text-slate-500">PDF: {cardStatus.replaceAll("_", " ")} · Email: {emailStatus.replaceAll("_", " ")}</span></td><td className="px-3 py-4"><span className="rounded-full bg-blue-50 px-2 py-1 text-blue-700">{application.status.replaceAll("_", " ")}</span><div className="mt-2 flex flex-wrap gap-1">{actions.map((action) => <button key={action.status} disabled={busy === application.id} onClick={() => void transition(application, action.status)} className="rounded border border-slate-200 px-2 py-1 text-[10px] text-slate-600 disabled:opacity-50">{action.label}</button>)}{application.status === "approved" && <button type="button" disabled={busy === application.id} onClick={() => void regenerateAdmitCard(application)} className="rounded border border-blue-300 px-2 py-1 text-[10px] font-semibold text-blue-800 disabled:opacity-40">{busy === application.id ? "Generating…" : application.admit_card_available ? "Regenerate admit card" : "Generate admit card"}</button>}<button type="button" disabled={application.status !== "approved"} onClick={() => { setUploadApplication(application); setUploadOpen(true); }} className="rounded border border-amber-300 px-2 py-1 text-[10px] font-semibold text-amber-800 disabled:opacity-40">Upload / Edit Marks &amp; OMR</button></div></td></tr>; })}</tbody></table></div>}</section>
    {uploadOpen && <MarksOMRUpload key={uploadApplication?.id ?? "bulk"} exams={exams} classes={options.classes} initialExamId={uploadApplication ? String(uploadApplication.exam.id) : examId} initialClass={uploadApplication ? uploadApplication.class_name : className} school={uploadApplication ? "" : school} application={uploadApplication} onClose={() => setUploadOpen(false)} onSaved={() => void load()}/>}
    {total > 50 && <div className="mt-4 flex items-center justify-end gap-3 text-[12px]"><button type="button" disabled={loading || page <= 1} onClick={() => void load(page - 1)} className="rounded border border-slate-200 px-3 py-2 disabled:opacity-40">Previous</button><span>Page {page} of {Math.ceil(total / 50)}</span><button type="button" disabled={loading || page * 50 >= total} onClick={() => void load(page + 1)} className="rounded border border-slate-200 px-3 py-2 disabled:opacity-40">Next</button></div>}
  </div>;
}
