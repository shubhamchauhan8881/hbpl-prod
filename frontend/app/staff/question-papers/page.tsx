"use client";

import { useCallback, useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";

const API = process.env.NEXT_PUBLIC_API_URL ?? "https://myhbpl.org";
const root = `${API}/api/v1/staff/question-papers`;
type Question = { section: string; question: string; a: string; b: string; c: string; d: string; correct: string; marks: string };
type Paper = { id: number; exam_id: number; exam_name: string; class_name: string; version: number; status: string; paper_code: string; duration_minutes: number; instructions: string; marks_per_question: string; negative_marking: string; questions: Question[]; question_count: number; total_marks: string };
type Exam = { id: number; name: string; allowed_classes: Array<string | number> };
type ImportError = { row: number; error: string };
const emptyQuestion = (marks = "2"): Question => ({ section: "", question: "", a: "", b: "", c: "", d: "", correct: "A", marks });
const input = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-amber-500";
const button = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-semibold text-[#12263d] hover:bg-slate-50 disabled:opacity-50";

async function request(path: string, init?: RequestInit) {
  const response = await fetch(`${root}${path}`, { cache: "no-store", ...init, headers: { Authorization: `Token ${token()}`, ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...init?.headers } });
  const contentType = response.headers.get("content-type") ?? "";
  if (!response.ok) {
    const data = contentType.includes("json") ? await response.json() : {};
    throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data) || `Request failed (${response.status}).`);
  }
  return contentType.includes("json") ? response.json() : response.blob();
}
function download(blob: Blob, filename: string) { const url = URL.createObjectURL(blob); const a = document.createElement("a"); a.href = url; a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }

export default function QuestionPapersPage() {
  const [exams, setExams] = useState<Exam[]>([]);
  const [papers, setPapers] = useState<Paper[]>([]);
  const [examId, setExamId] = useState(0);
  const [className, setClassName] = useState("");
  const [paper, setPaper] = useState<Paper | null>(null);
  const [draft, setDraft] = useState<Paper | null>(null);
  const [importPreview, setImportPreview] = useState<{ questions: Question[]; errors: ImportError[] } | null>(null);
  const [selectedClasses, setSelectedClasses] = useState<string[]>([]);
  const [previewKind, setPreviewKind] = useState<"paper" | "omr">("paper");
  const [previewUrls, setPreviewUrls] = useState<{ paper: string; omr: string }>({ paper: "", omr: "" });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const exam = exams.find(item => item.id === examId);
  const classes = (exam?.allowed_classes ?? []).map(value => String(value).replace(/^Class\s+/i, ""));

  const load = useCallback(async () => { try { const data = await request("/") as { exams: Exam[]; papers: Paper[] }; setExams(data.exams); setPapers(data.papers); setExamId(current => current || data.exams[0]?.id || 0); } catch (error) { setMessage(String(error)); } }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { setClassName(current => classes.includes(current) ? current : classes[0] ?? ""); setSelectedClasses([]); }, [examId, exams]);
  useEffect(() => { const selected = papers.find(item => item.exam_id === examId && item.class_name === className); setPaper(selected ?? null); setDraft(selected ? { ...selected, questions: selected.questions.map(q => ({ ...q })) } : null); setImportPreview(null); }, [examId, className, papers]);
  useEffect(() => {
    let cancelled = false;
    const urls: string[] = [];
    async function previews() {
      if (!paper?.questions.length) { setPreviewUrls({ paper: "", omr: "" }); return; }
      try {
        const [paperBlob, omrBlob] = await Promise.all([request(`/${paper.id}/pdf/paper/?preview=1`), request(`/${paper.id}/pdf/omr/?preview=1`)]);
        if (cancelled) return;
        const next = { paper: URL.createObjectURL(paperBlob as Blob), omr: URL.createObjectURL(omrBlob as Blob) };
        urls.push(next.paper, next.omr); setPreviewUrls(next);
      } catch { if (!cancelled) setPreviewUrls({ paper: "", omr: "" }); }
    }
    void previews(); return () => { cancelled = true; urls.forEach(URL.revokeObjectURL); };
  }, [paper]);

  async function start() {
    if (!examId || !className) return;
    setBusy(true); setMessage("");
    try { const created = await request("/", { method: "POST", body: JSON.stringify({ exam_id: examId, class_name: className }) }) as Paper; setPaper(created); setDraft({ ...created, questions: created.questions.map(q => ({ ...q })) }); await load(); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  }
  function updateQuestion(index: number, field: keyof Question, value: string) { setDraft(current => current ? { ...current, questions: current.questions.map((q, i) => i === index ? { ...q, [field]: value } : q) } : current); }
  function moveQuestion(index: number, delta: number) { setDraft(current => { if (!current || index + delta < 0 || index + delta >= current.questions.length) return current; const questions = [...current.questions]; [questions[index], questions[index + delta]] = [questions[index + delta], questions[index]]; return { ...current, questions }; }); }
  async function save() {
    if (!draft) return;
    setBusy(true); setMessage("");
    try { const saved = await request(`/${draft.id}/`, { method: "PUT", body: JSON.stringify(draft) }) as Paper; setPaper(saved); setDraft({ ...saved, questions: saved.questions.map(q => ({ ...q })) }); await load(); setMessage("Draft saved."); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  }
  async function finalize() {
    if (!paper || !window.confirm("Finalize this version? It will be locked for editing.")) return;
    setBusy(true); setMessage("");
    try { const result = await request(`/${paper.id}/finalize/`, { method: "POST", body: "{}" }) as Paper; setPaper(result); setDraft(result); await load(); setMessage("Paper finalized. Both PDFs now use this version."); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  }
  async function importFile(file: File) { setBusy(true); setMessage(""); const body = new FormData(); body.append("file", file); try { setImportPreview(await request("/import/", { method: "POST", body }) as { questions: Question[]; errors: ImportError[] }); } catch (error) { setMessage(String(error)); } finally { setBusy(false); } }
  async function getFile(path: string, name: string) { try { download(await request(path) as Blob, name); } catch (error) { setMessage(String(error)); } }
  async function getZip() { setBusy(true); setMessage(""); try { download(await request("/zip/", { method: "POST", body: JSON.stringify({ exam_id: examId, classes: selectedClasses }) }) as Blob, `HBPL_question_papers_OMR.zip`); } catch (error) { setMessage(String(error)); } finally { setBusy(false); } }
  async function getBoth() { if (!paper) return; await Promise.all([getFile(`/${paper.id}/pdf/paper/`, `HBPL_class-${paper.class_name}_paper.pdf`), getFile(`/${paper.id}/pdf/omr/`, `HBPL_class-${paper.class_name}_OMR.pdf`)]); }
  const ready = (name: string) => papers.find(item => item.exam_id === examId && item.class_name === name && item.status === "finalized" && item.question_count > 0 && item.question_count <= 50);

  return <div className="mx-auto max-w-7xl space-y-7">
    <div><p className="text-xs font-bold uppercase tracking-[.22em] text-[#a77929]">Exam preparation</p><h1 className="mt-1 font-heading text-3xl font-extrabold text-[#12263d]">Question Papers & OMR</h1><p className="mt-2 text-sm text-slate-600">Build a class paper, review its matching blank OMR, then finalize the version.</p></div>
    {message && <p role="alert" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-[#603f0c]">{message}</p>}
    <section className="grid gap-4 rounded-2xl border border-slate-200 bg-white p-5 md:grid-cols-[2fr_1fr_auto]"><label className="text-sm font-semibold text-[#12263d]">Exam<select className={`mt-2 ${input}`} value={examId} onChange={e => setExamId(Number(e.target.value))}>{exams.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label className="text-sm font-semibold text-[#12263d]">Class<select className={`mt-2 ${input}`} value={className} onChange={e => setClassName(e.target.value)}>{classes.map(name => <option key={name} value={name}>Class {name}</option>)}</select></label><div className="flex items-end"><button type="button" disabled={busy || !className || !!paper && paper.status === "draft"} onClick={() => void start()} className={`${button} w-full`}>{paper?.status === "finalized" ? "New draft version" : paper ? "Draft open" : "Create draft"}</button></div></section>

    {draft && <section className="space-y-6 rounded-2xl border border-slate-200 bg-white p-5"><div className="flex flex-wrap items-center justify-between gap-3"><h2 className="font-heading text-xl font-bold text-[#12263d]">Class {draft.class_name} · Version {draft.version} <span className="ml-2 rounded-full bg-slate-100 px-2 py-1 text-xs uppercase">{draft.status}</span></h2><p className="text-sm font-semibold text-[#805a19]">{draft.questions.length} questions · {draft.questions.reduce((sum, q) => sum + (Number(q.marks) || 0), 0)} marks</p></div>
      <div className="grid gap-4 md:grid-cols-4"><label className="text-xs font-semibold">Paper code<input disabled={draft.status !== "draft"} className={`mt-1 ${input}`} value={draft.paper_code} onChange={e => setDraft({ ...draft, paper_code: e.target.value })} /></label><label className="text-xs font-semibold">Duration (minutes)<input disabled={draft.status !== "draft"} type="number" min="1" className={`mt-1 ${input}`} value={draft.duration_minutes} onChange={e => setDraft({ ...draft, duration_minutes: Number(e.target.value) })} /></label><label className="text-xs font-semibold">Default marks per question<input disabled={draft.status !== "draft"} type="number" min="0.01" step="0.01" className={`mt-1 ${input}`} value={draft.marks_per_question} onChange={e => setDraft({ ...draft, marks_per_question: e.target.value })} /></label><label className="text-xs font-semibold">Negative marking<input disabled={draft.status !== "draft"} type="number" min="0" step="0.01" className={`mt-1 ${input}`} value={draft.negative_marking} onChange={e => setDraft({ ...draft, negative_marking: e.target.value })} /></label></div>
      <label className="block text-xs font-semibold">Instructions (English or Hindi)<textarea disabled={draft.status !== "draft"} className={`mt-1 min-h-20 ${input}`} value={draft.instructions} onChange={e => setDraft({ ...draft, instructions: e.target.value })} /></label>
      {draft.status === "draft" && <div className="flex flex-wrap items-center gap-3"><button type="button" className={button} onClick={() => setDraft({ ...draft, questions: [...draft.questions, emptyQuestion(draft.marks_per_question)] })}>Add question</button><button type="button" className={button} onClick={() => void getFile("/template/", "HBPL_question_import_template.xlsx")}>Download Excel template</button><label className={`${button} cursor-pointer`}>Import Excel<input type="file" accept=".xlsx" className="sr-only" onChange={e => { const file = e.target.files?.[0]; if (file) void importFile(file); e.target.value = ""; }} /></label></div>}
      {importPreview && <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm"><p className="font-bold">Import preview: {importPreview.questions.length} valid rows, {importPreview.errors.length} errors</p>{importPreview.errors.map((error, i) => <p key={i} className="text-red-700">Row {error.row}: {error.error}</p>)}{importPreview.errors.length === 0 && <button type="button" className={`mt-3 ${button}`} onClick={() => { setDraft(current => current ? { ...current, questions: [...current.questions, ...importPreview.questions] } : current); setImportPreview(null); }}>Add previewed questions to draft</button>}</div>}
      <div className="space-y-4">{draft.questions.map((q, index) => <div key={index} className="rounded-xl border border-slate-200 bg-[#f9fafb] p-4"><div className="mb-3 flex items-center justify-between"><strong className="text-sm text-[#12263d]">Question {index + 1}</strong>{draft.status === "draft" && <div className="flex gap-2"><button type="button" className={button} onClick={() => moveQuestion(index, -1)} aria-label={`Move question ${index + 1} up`}>↑</button><button type="button" className={button} onClick={() => moveQuestion(index, 1)} aria-label={`Move question ${index + 1} down`}>↓</button><button type="button" className={button} onClick={() => setDraft({ ...draft, questions: draft.questions.filter((_, i) => i !== index) })}>Remove</button></div>}</div><div className="grid gap-3 md:grid-cols-2">{(["section", "question", "a", "b", "c", "d", "correct", "marks"] as const).map(field => <label key={field} className="text-xs font-semibold uppercase text-slate-600">{field === "section" ? "Subject section" : field === "correct" ? "Correct option" : field.length === 1 ? `Option ${field.toUpperCase()}` : field}{field === "correct" ? <select disabled={draft.status !== "draft"} className={`mt-1 ${input}`} value={q.correct} onChange={e => updateQuestion(index, field, e.target.value)}>{["A", "B", "C", "D"].map(letter => <option key={letter}>{letter}</option>)}</select> : <input disabled={draft.status !== "draft"} className={`mt-1 ${input}`} type={field === "marks" ? "number" : "text"} step={field === "marks" ? "0.01" : undefined} value={q[field]} onChange={e => updateQuestion(index, field, e.target.value)} />}</label>)}</div></div>)}</div>
      {draft.status === "draft" && <div className="flex flex-wrap gap-3"><button type="button" disabled={busy} className="rounded-lg bg-[#12263d] px-4 py-2 text-sm font-bold text-white disabled:opacity-50" onClick={() => void save()}>Save draft</button><button type="button" disabled={busy || paper?.status !== "draft" || !paper.question_count} className={button} onClick={() => void finalize()}>Finalize saved version</button></div>}
    </section>}

    {paper && <section className="space-y-4"><div className="flex flex-wrap gap-2"><button className={button} onClick={() => void getFile(`/${paper.id}/pdf/paper/`, `HBPL_class-${paper.class_name}_paper.pdf`)}>Download Question Paper</button><button className={button} onClick={() => void getFile(`/${paper.id}/pdf/omr/`, `HBPL_class-${paper.class_name}_OMR.pdf`)}>Download OMR Sheet</button><button className={button} onClick={() => void getFile(`/${paper.id}/pdf/key/`, `HBPL_class-${paper.class_name}_answer_key.pdf`)}>Staff Answer Key</button><button className={button} onClick={() => void getBoth()}>Download Both</button></div>{paper.status === "draft" && <p className="text-sm font-bold text-red-700">Draft preview · review and finalize before distribution.</p>}<div className="flex gap-2 md:hidden"><button className={button} onClick={() => setPreviewKind("paper")}>Question paper</button><button className={button} onClick={() => setPreviewKind("omr")}>OMR sheet</button></div><div className="grid gap-4 md:grid-cols-2">{(["paper", "omr"] as const).map(kind => <div key={kind} className={`${previewKind !== kind ? "hidden md:block" : ""} overflow-hidden rounded-xl border border-slate-200 bg-white`}><p className="border-b border-slate-200 px-4 py-2 text-sm font-bold text-[#12263d]">{kind === "paper" ? "Question Paper" : "Matching OMR Sheet"}</p>{previewUrls[kind] ? <iframe title={`${kind} preview`} src={previewUrls[kind]} className="h-[620px] w-full" /> : <p className="p-6 text-sm text-slate-500">Save questions to preview this PDF.</p>}</div>)}</div></section>}

    <section className="rounded-2xl border border-slate-200 bg-white p-5"><h2 className="font-heading text-lg font-bold text-[#12263d]">Multi-class download</h2><p className="mt-1 text-sm text-slate-600">Select classes from this exam. Only finalized versions are included.</p><div className="mt-4 flex flex-wrap gap-3">{classes.map(name => <label key={name} className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm"><input type="checkbox" checked={selectedClasses.includes(name)} onChange={e => setSelectedClasses(current => e.target.checked ? [...current, name] : current.filter(value => value !== name))} />Class {name} <span className={ready(name) ? "text-emerald-700" : "text-amber-700"}>{ready(name) ? "Ready" : "No finalized paper"}</span></label>)}</div><button type="button" disabled={busy || selectedClasses.length === 0} className={`mt-4 ${button}`} onClick={() => void getZip()}>Download selected classes ZIP</button></section>
  </div>;
}
