"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import { deleteStaffExamPrize, ExamPrize, fetchStaffExams, fetchStaffExamPrizes, ManagedExam, saveStaffExamPrize } from "@/src/lib/exams-api";

const input = "mt-1 w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-800";
export default function ExamPrizesPage() {
  const params = useSearchParams();
  const [exams, setExams] = useState<ManagedExam[]>([]);
  const [examId, setExamId] = useState(Number(params.get("exam") || 0));
  const [prizes, setPrizes] = useState<ExamPrize[]>([]);
  const [editing, setEditing] = useState<ExamPrize | null>(null);
  const [eligibility, setEligibility] = useState<ExamPrize["eligibility_type"]>("single_rank");
  const [rankStart, setRankStart] = useState(""); const [rankEnd, setRankEnd] = useState("");
  const [title, setTitle] = useState(""); const [description, setDescription] = useState(""); const [alt, setAlt] = useState("");
  const [image, setImage] = useState<File | null>(null); const [imagePreview, setImagePreview] = useState("");
  const [published, setPublished] = useState(false); const [busy, setBusy] = useState(false); const [notice, setNotice] = useState(""); const [error, setError] = useState("");
  const auth = token();

  async function reload(id = examId) { if (!id) return; setPrizes(await fetchStaffExamPrizes(auth, id)); }
  useEffect(() => { fetchStaffExams(auth).then((items) => { setExams(items); if (!examId && items.length) setExamId(items[0].id); }).catch((err) => setError(err.message)); }, [auth]);
  useEffect(() => { if (examId) reload(examId).catch((err) => setError(err.message)); }, [examId, auth]);
  function clearForm() { setEditing(null); setEligibility("single_rank"); setRankStart(""); setRankEnd(""); setTitle(""); setDescription(""); setAlt(""); setImage(null); setImagePreview(""); setPublished(false); }
  function edit(item: ExamPrize) { setEditing(item); setEligibility(item.eligibility_type); setRankStart(String(item.rank_start ?? "")); setRankEnd(String(item.rank_end ?? "")); setTitle(item.title); setDescription(item.description); setAlt(item.image_alt_text); setImage(null); setImagePreview(item.image_url ?? ""); setPublished(Boolean(item.is_published)); setNotice(""); setError(""); }
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const body = new FormData(); body.append("eligibility_type", eligibility); body.append("rank_start", eligibility === "participant" ? "" : rankStart); body.append("rank_end", eligibility === "rank_range" ? rankEnd : ""); body.append("title", title.trim()); body.append("description", description.trim()); body.append("image_alt_text", alt.trim()); body.append("is_published", String(published)); body.append("sort_order", String(editing?.sort_order ?? prizes.length)); if (image) body.append("image", image);
    try { await saveStaffExamPrize(auth, examId, body, editing?.id); setNotice(editing ? "Prize entry updated." : "Prize entry added."); clearForm(); await reload(); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to save prize entry."); } finally { setBusy(false); }
  }
  async function remove(item: ExamPrize) { if (!window.confirm(`Remove ${item.title}?`)) return; try { await deleteStaffExamPrize(auth, examId, item.id); await reload(); setNotice("Prize entry removed."); } catch (err) { setError(err instanceof Error ? err.message : "Unable to remove entry."); } }
  async function move(item: ExamPrize, delta: number) { const ordered = [...prizes].sort((a, b) => a.sort_order - b.sort_order); const index = ordered.findIndex((p) => p.id === item.id); const other = ordered[index + delta]; if (!other) return; const a = new FormData(); const b = new FormData(); a.append("sort_order", String(other.sort_order)); b.append("sort_order", String(item.sort_order)); try { await Promise.all([saveStaffExamPrize(auth, examId, a, item.id), saveStaffExamPrize(auth, examId, b, other.id)]); await reload(); } catch (err) { setError(err instanceof Error ? err.message : "Unable to reorder entries."); } }

  const selectedExam = exams.find((item) => item.id === examId);
  return <main className="mx-auto max-w-6xl space-y-6 px-4 py-8 text-slate-800 sm:px-6">
    <div><Link href="/staff/exams" className="text-xs font-semibold text-amber-800">← Exams</Link><p className="mt-4 text-[10px] font-bold uppercase tracking-[.18em] text-amber-700">Exam editor</p><h1 className="mt-1 text-2xl font-extrabold text-[#172438]">Prizes &amp; Recognition</h1><p className="mt-2 text-sm text-slate-500">Entries are linked to one examination. Only published entries for published exams appear publicly.</p></div>
    {(error || notice) && <p role={error ? "alert" : "status"} className={`rounded-xl p-3 text-sm ${error ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-700"}`}>{error || notice}</p>}
    <label className="block max-w-xl text-xs font-semibold">Select examination<select className={input} value={examId} onChange={(e) => { setExamId(Number(e.target.value)); clearForm(); }}><option value={0}>Choose an examination</option>{exams.map((exam) => <option key={exam.id} value={exam.id}>{exam.name} · {exam.session?.name}</option>)}</select></label>
    {selectedExam && <><p className="text-xs text-slate-500">Ranking: {selectedExam.ranking_scope ? (selectedExam.ranking_scope === "overall" ? "Overall" : "Class-wise") : "Not confirmed"}. Confirm the ranking scope in exam settings before adding a scope label.</p>
    <div className="grid gap-6 lg:grid-cols-[1.1fr_.9fr]">
      <section className="rounded-2xl border border-slate-200 bg-white p-5"><h2 className="font-bold">Current entries</h2>{!prizes.length && <p className="mt-4 text-sm text-slate-500">No prize entries yet.</p>}<div className="mt-3 divide-y divide-slate-100">{prizes.map((item, index) => <div key={item.id} className="flex items-center gap-3 py-3"><div className="grid h-14 w-14 shrink-0 place-items-center overflow-hidden rounded-lg bg-[#f7f6f1]">{item.image_url ? <img src={item.image_url} alt="" className="h-full w-full object-contain"/> : <span className="text-xs text-slate-400">No photo</span>}</div><div className="min-w-0 flex-1"><p className="truncate text-sm font-bold">{item.title}</p><p className="text-xs text-slate-500">{item.eligibility_type === "participant" ? "Every participant" : item.eligibility_type === "single_rank" ? `Rank ${item.rank_start}` : `Ranks ${item.rank_start}–${item.rank_end}`} · {item.is_published ? "Published" : "Draft"}</p></div><div className="flex flex-wrap justify-end gap-1"><button disabled={index === 0} onClick={() => void move(item, -1)} className="rounded px-2 py-1 text-xs disabled:opacity-30" aria-label="Move up">↑</button><button disabled={index === prizes.length - 1} onClick={() => void move(item, 1)} className="rounded px-2 py-1 text-xs disabled:opacity-30" aria-label="Move down">↓</button><button onClick={() => edit(item)} className="px-2 py-1 text-xs font-semibold text-blue-700">Edit</button><button onClick={() => void remove(item)} className="px-2 py-1 text-xs text-red-600">Remove</button></div></div>)}</div></section>
      <form onSubmit={submit} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5"><h2 className="font-bold">{editing ? "Edit prize" : "Add prize"}</h2>
        <label className="block text-xs font-semibold">Eligibility type<select className={input} value={eligibility} onChange={(e) => setEligibility(e.target.value as ExamPrize["eligibility_type"])}><option value="single_rank">Single rank</option><option value="rank_range">Inclusive rank range</option><option value="participant">Every participant</option></select></label>
        {eligibility !== "participant" && <div className="grid grid-cols-2 gap-3"><label className="text-xs font-semibold">{eligibility === "single_rank" ? "Rank" : "First rank"}<input required min="1" type="number" className={input} value={rankStart} onChange={(e) => setRankStart(e.target.value)}/></label>{eligibility === "rank_range" && <label className="text-xs font-semibold">Last rank<input required min={rankStart || 1} type="number" className={input} value={rankEnd} onChange={(e) => setRankEnd(e.target.value)}/></label>}</div>}
        <label className="block text-xs font-semibold">Title<input required maxLength={200} className={input} value={title} onChange={(e) => setTitle(e.target.value)}/></label><label className="block text-xs font-semibold">Short description (optional)<textarea maxLength={500} rows={3} className={input} value={description} onChange={(e) => setDescription(e.target.value)}/></label>
        <label className="block text-xs font-semibold">Prize photo or certificate preview<input type="file" accept="image/jpeg,image/png,image/webp" className={input} onChange={(e) => { const file = e.target.files?.[0] ?? null; setImage(file); setImagePreview(file ? URL.createObjectURL(file) : imagePreview); }}/><span className="mt-1 block font-normal text-slate-500">JPEG, PNG, or WebP · maximum 5 MB</span></label>{imagePreview && <img src={imagePreview} alt="Image preview" className="h-36 w-full rounded-xl bg-slate-50 object-contain"/>}<label className="block text-xs font-semibold">Image alt text<input maxLength={250} className={input} value={alt} onChange={(e) => setAlt(e.target.value)}/></label><label className="flex items-center gap-2 text-xs font-semibold"><input type="checkbox" checked={published} onChange={(e) => setPublished(e.target.checked)}/> Published</label>
        <div className="flex gap-2"><button disabled={busy || !examId} className="rounded-xl bg-[#172438] px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50">{busy ? "Saving…" : editing ? "Save changes" : "Add entry"}</button>{editing && <button type="button" onClick={clearForm} className="rounded-xl border px-4 py-2.5 text-sm">Cancel</button>}</div>
      </form></div></>}
  </main>;
}
