"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { token } from "@/src/lib/staff-auth";

const API = process.env.NEXT_PUBLIC_API_URL ?? "https://myhbpl.org";
const base = `${API}/api/admin/events/`;
const field = "w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm outline-none focus:border-[#b8862c] focus:ring-2 focus:ring-[#b8862c]/20";
const categories = ["exam", "cricket", "academic", "workshop", "community", "volunteer"];
type EventRecord = { id: number; title: string; category: string; date: string; end_date: string | null; location: string; description: string; poster_url: string | null; action_label: string; action_url: string; is_published: boolean; is_archived: boolean };
type Exam = { id: number; name: string };
type Form = Omit<EventRecord, "id" | "poster_url" | "is_published" | "is_archived"> & { id?: number; poster_url?: string | null };
const empty: Form = { title: "", category: "community", date: "", end_date: "", location: "", description: "", action_label: "", action_url: "" };
const localInput = (date: string | null | undefined) => date ? new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(date)).replace(" ", "T") : "";
const toISO = (value: string) => value ? new Date(`${value}:00+05:30`).toISOString() : "";

export default function StaffEventsPage() {
  const [items, setItems] = useState<EventRecord[]>([]);
  const [exams, setExams] = useState<Exam[]>([]);
  const [form, setForm] = useState<Form | null>(null);
  const [poster, setPoster] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [search, setSearch] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const visible = useMemo(() => items.filter(item => `${item.title} ${item.category} ${item.location}`.toLowerCase().includes(search.toLowerCase())), [items, search]);

  const load = useCallback(async () => {
    try {
      const headers = { Authorization: `Token ${token()}` };
      const response = await fetch(base, { headers, cache: "no-store" });
      if (!response.ok) throw new Error("Could not load events.");
      setItems(await response.json());
      const examsResponse = await fetch(`${API}/api/v1/staff/exams/`, { headers, cache: "no-store" });
      if (examsResponse.ok) { const data = await examsResponse.json(); setExams(Array.isArray(data) ? data : data.results ?? []); }
    } catch (error) { setErrors({ form: error instanceof Error ? error.message : "Could not load events." }); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (!poster) { setPreview(""); return; } const url = URL.createObjectURL(poster); setPreview(url); return () => URL.revokeObjectURL(url); }, [poster]);

  function begin(item?: EventRecord) { setForm(item ? { ...item, date: localInput(item.date), end_date: localInput(item.end_date) } : { ...empty }); setPoster(null); setErrors({}); }
  function update(key: keyof Form, value: string) { setForm(current => current ? { ...current, [key]: value } : current); setErrors(current => ({ ...current, [key]: "" })); }
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!form) return;
    setBusy(true); setErrors({});
    try {
      const data = new FormData();
      for (const key of ["title", "category", "location", "description", "action_label", "action_url"] as const) data.append(key, form[key] || "");
      data.append("date", toISO(form.date));
      data.append("end_date", toISO(form.end_date || ""));
      if (poster) data.append("poster", poster);
      const response = await fetch(`${base}${form.id ? `${form.id}/` : ""}`, { method: form.id ? "PATCH" : "POST", headers: { Authorization: `Token ${token()}` }, body: data });
      const result = await response.json();
      if (!response.ok) { setErrors(Object.fromEntries(Object.entries(result).map(([key, value]) => [key, Array.isArray(value) ? value.join(" ") : typeof value === "object" ? JSON.stringify(value) : String(value)]))); return; }
      setForm(null); setPoster(null); await load();
    } catch { setErrors({ form: "Could not save event. Please try again." }); }
    finally { setBusy(false); }
  }
  async function status(item: EventRecord, action: "publish" | "unpublish" | "archive") {
    if (action === "archive" && !window.confirm(`Archive ${item.title}?`)) return;
    setBusy(true); setErrors({});
    try {
      const response = await fetch(`${base}${item.id}/status/`, { method: "POST", headers: { Authorization: `Token ${token()}`, "Content-Type": "application/json" }, body: JSON.stringify({ action }) });
      if (!response.ok) throw new Error("Could not change publication status.");
      await load();
    } catch (error) { setErrors({ form: String(error) }); }
    finally { setBusy(false); }
  }

  return <div className="mx-auto max-w-6xl space-y-7">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[.22em] text-[#a77929]">Content</p><h1 className="mt-1 font-heading text-3xl font-extrabold text-[#11243a]">Events</h1><p className="mt-1 text-sm text-slate-500">Draft events remain private until published.</p></div><button type="button" onClick={() => begin()} className="rounded-xl bg-[#11243a] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#203e5e]">Add event</button></div>
    {errors.form && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{errors.form}</p>}
    {form && <form onSubmit={save} className="space-y-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-7"><div className="flex items-center justify-between"><h2 className="font-heading text-xl font-bold text-[#11243a]">{form.id ? "Edit event" : "New event"}</h2><button type="button" onClick={() => setForm(null)} className="text-sm text-slate-500">Close</button></div>
      <div className="grid gap-5 md:grid-cols-2">
        <label className="text-sm font-semibold">Title *<input required className={`mt-1 ${field}`} value={form.title} onChange={e => update("title", e.target.value)} />{errors.title && <span className="block text-xs text-red-600">{errors.title}</span>}</label>
        <label className="text-sm font-semibold">Category<select className={`mt-1 ${field}`} value={form.category} onChange={e => update("category", e.target.value)}>{categories.map(category => <option key={category} value={category}>{category[0].toUpperCase() + category.slice(1)}</option>)}</select>{errors.category && <span className="block text-xs text-red-600">{errors.category}</span>}</label>
        <label className="text-sm font-semibold">Start date and time (IST) *<input required type="datetime-local" className={`mt-1 ${field}`} value={form.date} onChange={e => update("date", e.target.value)} />{errors.date && <span className="block text-xs text-red-600">{errors.date}</span>}</label>
        <label className="text-sm font-semibold">End date and time (IST)<input type="datetime-local" className={`mt-1 ${field}`} value={form.end_date || ""} onChange={e => update("end_date", e.target.value)} />{errors.end_date && <span className="block text-xs text-red-600">{errors.end_date}</span>}</label>
        <label className="text-sm font-semibold">Venue<input className={`mt-1 ${field}`} value={form.location} onChange={e => update("location", e.target.value)} />{errors.location && <span className="block text-xs text-red-600">{errors.location}</span>}</label>
        <label className="text-sm font-semibold">Action label<input className={`mt-1 ${field}`} placeholder="Register, View details…" value={form.action_label} onChange={e => update("action_label", e.target.value)} />{errors.action_label && <span className="block text-xs text-red-600">{errors.action_label}</span>}</label>
        <label className="text-sm font-semibold md:col-span-2">Short description<textarea className={`mt-1 min-h-24 ${field}`} value={form.description} onChange={e => update("description", e.target.value)} />{errors.description && <span className="block text-xs text-red-600">{errors.description}</span>}</label>
        <label className="text-sm font-semibold md:col-span-2">Action destination<input className={`mt-1 ${field}`} placeholder="/exams/register?exam=2 or /cricket/register" value={form.action_url} onChange={e => update("action_url", e.target.value)} />{errors.action_url && <span className="block text-xs text-red-600">{errors.action_url}</span>}{exams.length > 0 && <select className={`mt-2 ${field}`} value="" onChange={e => { const selected = exams.find(exam => String(exam.id) === e.target.value); if (selected) { setForm(current => current ? { ...current, action_label: "Register", action_url: `/exams/register?exam=${selected.id}` } : current); } }}><option value="">Or choose an existing exam…</option>{exams.map(exam => <option key={exam.id} value={exam.id}>{exam.name}</option>)}</select>}</label>
      </div>
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><p className="mb-3 text-sm font-semibold">Poster (optional, JPEG/PNG/WebP, up to 5 MB)</p>{(preview || form.poster_url) && <img src={preview || form.poster_url || ""} alt="Event poster preview" className="mb-3 h-36 max-w-full rounded-lg bg-white object-contain" />}<label className="cursor-pointer text-sm font-semibold text-[#805a19] underline">{preview || form.poster_url ? "Replace poster" : "Choose poster"}<input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={e => setPoster(e.target.files?.[0] ?? null)} /></label>{errors.poster && <p className="mt-2 text-xs text-red-600">{errors.poster}</p>}</div>
      <button disabled={busy} className="rounded-xl bg-[#11243a] px-5 py-2.5 text-sm font-bold text-white disabled:opacity-50">{busy ? "Saving…" : form.id ? "Save changes" : "Save draft"}</button>
    </form>}
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><label className="block text-sm font-semibold text-[#11243a]">Search events<input className={`mt-2 ${field}`} value={search} onChange={e => setSearch(e.target.value)} placeholder="Title, category, or venue" /></label></div>
    <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm"><table className="w-full min-w-[760px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr><th className="px-4 py-3">Title</th><th className="px-4 py-3">Category</th><th className="px-4 py-3">Start (IST)</th><th className="px-4 py-3">Venue</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Actions</th></tr></thead><tbody>{loading ? <tr><td colSpan={6} className="p-8 text-center text-slate-500">Loading…</td></tr> : visible.length === 0 ? <tr><td colSpan={6} className="p-8 text-center text-slate-500">No matching events.</td></tr> : visible.map(item => <tr key={item.id} className="border-t border-slate-100"><td className="px-4 py-4 font-semibold text-[#11243a]">{item.title}</td><td className="px-4 py-4 capitalize">{item.category}</td><td className="px-4 py-4">{new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }).format(new Date(item.date))}</td><td className="px-4 py-4">{item.location || "—"}</td><td className="px-4 py-4 capitalize">{item.is_archived ? "Archived" : item.is_published ? "Published" : "Draft"}</td><td className="px-4 py-4"><div className="flex flex-wrap gap-3"><button type="button" className="font-semibold text-[#805a19] hover:underline" onClick={() => begin(item)}>Edit</button>{item.is_published ? <button type="button" disabled={busy} className="font-semibold text-slate-700 hover:underline" onClick={() => void status(item, "unpublish")}>Unpublish</button> : <button type="button" disabled={busy} className="font-semibold text-emerald-700 hover:underline" onClick={() => void status(item, "publish")}>Publish</button>}{!item.is_archived && <button type="button" disabled={busy} className="font-semibold text-red-600 hover:underline" onClick={() => void status(item, "archive")}>Archive</button>}</div></td></tr>)}</tbody></table></div>
  </div>;
}
