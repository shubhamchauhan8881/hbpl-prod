"use client";

import { useCallback, useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";

const API = process.env.NEXT_PUBLIC_API_URL ?? "https://myhbpl.org";

type Sponsor = {
  id: number; business_name: string; description: string; founder_name: string;
  founder_designation: string; logo_url: string | null; founder_photo_url: string | null;
  event: number | null; event_title: string | null; season: string; website_url: string;
  display_order: number; status: "draft" | "published" | "archived";
};
type Event = { id: number; title: string; date: string };
type FieldErrors = Record<string, string>;
const blank: Partial<Sponsor> = { business_name: "", description: "", founder_name: "", founder_designation: "", event: null, season: "", website_url: "", display_order: 0 };
const fieldClass = "w-full rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none focus:border-[#b8862c] focus:ring-2 focus:ring-[#b8862c]/20";
const labelClass = "block space-y-1.5 text-sm font-semibold text-[#11243a]";

export default function StaffSponsorsPage() {
  const [items, setItems] = useState<Sponsor[]>([]);
  const [events, setEvents] = useState<Event[]>([]);
  const [editing, setEditing] = useState<Partial<Sponsor> | null>(null);
  const [logo, setLogo] = useState<File | null>(null);
  const [founderPhoto, setFounderPhoto] = useState<File | null>(null);
  const [logoPreview, setLogoPreview] = useState("");
  const [photoPreview, setPhotoPreview] = useState("");
  const [errors, setErrors] = useState<FieldErrors>({});
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const headers = { Authorization: `Token ${token()}` };
      const [sponsorResponse, eventResponse] = await Promise.all([
        fetch(`${API}/api/admin/sponsors/`, { headers, cache: "no-store" }),
        fetch(`${API}/api/admin/sponsors/events/`, { headers, cache: "no-store" }),
      ]);
      if (!sponsorResponse.ok || !eventResponse.ok) throw new Error("Could not load sponsors.");
      setItems(await sponsorResponse.json());
      setEvents(await eventResponse.json());
    } catch (error) { setErrors({ form: error instanceof Error ? error.message : "Could not load sponsors." }); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!logo) { setLogoPreview(""); return; }
    const url = URL.createObjectURL(logo); setLogoPreview(url); return () => URL.revokeObjectURL(url);
  }, [logo]);
  useEffect(() => {
    if (!founderPhoto) { setPhotoPreview(""); return; }
    const url = URL.createObjectURL(founderPhoto); setPhotoPreview(url); return () => URL.revokeObjectURL(url);
  }, [founderPhoto]);

  function start(sponsor: Partial<Sponsor>) { setEditing({ ...sponsor }); setLogo(null); setFounderPhoto(null); setErrors({}); }
  function change(key: keyof Sponsor, value: string | number | null) { setEditing(current => current ? { ...current, [key]: value } : current); setErrors(current => ({ ...current, [key]: "" })); }
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing) return;
    setBusy(true); setErrors({});
    const body = new FormData();
    for (const key of ["business_name", "description", "founder_name", "founder_designation", "season", "website_url", "display_order"] as const) body.append(key, String(editing[key] ?? ""));
    body.append("event", editing.event ? String(editing.event) : "");
    if (logo) body.append("logo", logo);
    if (founderPhoto) body.append("founder_photo", founderPhoto);
    try {
      const response = await fetch(`${API}/api/admin/sponsors/${editing.id ? `${editing.id}/` : ""}`, { method: editing.id ? "PATCH" : "POST", headers: { Authorization: `Token ${token()}` }, body });
      const data = await response.json();
      if (!response.ok) { setErrors(Object.fromEntries(Object.entries(data).map(([key, value]) => [key, Array.isArray(value) ? value.join(" ") : String(value)]))); return; }
      setEditing(null); setLogo(null); setFounderPhoto(null); await load();
    } catch { setErrors({ form: "Could not save this sponsor. Please try again." }); }
    finally { setBusy(false); }
  }
  async function setStatus(sponsor: Sponsor, action: "publish" | "unpublish" | "archive") {
    if (action === "archive" && !window.confirm(`Archive ${sponsor.business_name}?`)) return;
    setBusy(true); setErrors({});
    try {
      const response = await fetch(`${API}/api/admin/sponsors/${sponsor.id}/status/`, { method: "POST", headers: { Authorization: `Token ${token()}`, "Content-Type": "application/json" }, body: JSON.stringify({ action }) });
      const data = await response.json();
      if (!response.ok) { setErrors({ form: Object.values(data).flat().join(" ") }); return; }
      await load();
    } catch { setErrors({ form: "Could not update publication status." }); }
    finally { setBusy(false); }
  }

  return <div className="mx-auto max-w-6xl space-y-7">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="text-xs font-bold uppercase tracking-[0.22em] text-[#a77929]">Content</p><h1 className="mt-1 font-heading text-3xl font-extrabold text-[#11243a]">Sponsors</h1><p className="mt-1 text-sm text-slate-500">Manage the businesses featured on Our Sponsors.</p></div><button type="button" onClick={() => start(blank)} className="rounded-xl bg-[#11243a] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#203e5e]">Add sponsor</button></div>
    {errors.form && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{errors.form}</p>}

    {editing && <form onSubmit={save} className="space-y-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-7">
      <div className="flex items-center justify-between"><h2 className="font-heading text-xl font-bold text-[#11243a]">{editing.id ? "Edit sponsor" : "New sponsor"}</h2><button type="button" onClick={() => setEditing(null)} className="text-sm text-slate-500 hover:text-slate-900">Close</button></div>
      <div className="grid gap-5 md:grid-cols-2">
        <label className={labelClass}>Business name *<input className={fieldClass} value={editing.business_name ?? ""} onChange={e => change("business_name", e.target.value)} required />{errors.business_name && <span className="block text-xs text-red-600">{errors.business_name}</span>}</label>
        <label className={labelClass}>Website URL<input className={fieldClass} type="url" placeholder="https://example.com" value={editing.website_url ?? ""} onChange={e => change("website_url", e.target.value)} />{errors.website_url && <span className="block text-xs text-red-600">{errors.website_url}</span>}</label>
        <label className={`${labelClass} md:col-span-2`}>What the business does *<textarea className={`${fieldClass} min-h-24 resize-y`} value={editing.description ?? ""} onChange={e => change("description", e.target.value)} required />{errors.description && <span className="block text-xs text-red-600">{errors.description}</span>}</label>
        <label className={labelClass}>Founder full name *<input className={fieldClass} value={editing.founder_name ?? ""} onChange={e => change("founder_name", e.target.value)} required />{errors.founder_name && <span className="block text-xs text-red-600">{errors.founder_name}</span>}</label>
        <label className={labelClass}>Founder designation<input className={fieldClass} value={editing.founder_designation ?? ""} onChange={e => change("founder_designation", e.target.value)} />{errors.founder_designation && <span className="block text-xs text-red-600">{errors.founder_designation}</span>}</label>
        <label className={labelClass}>Sponsored event<select className={fieldClass} value={editing.event ?? ""} onChange={e => change("event", e.target.value ? Number(e.target.value) : null)}><option value="">No linked event</option>{events.map(event => <option key={event.id} value={event.id}>{event.title}</option>)}</select>{errors.event && <span className="block text-xs text-red-600">{errors.event}</span>}</label>
        <label className={labelClass}>Season or campaign<input className={fieldClass} value={editing.season ?? ""} onChange={e => change("season", e.target.value)} />{errors.season && <span className="block text-xs text-red-600">{errors.season}</span>}</label>
        <label className={labelClass}>Display order<input className={fieldClass} type="number" min="0" value={editing.display_order ?? 0} onChange={e => change("display_order", Number(e.target.value))} />{errors.display_order && <span className="block text-xs text-red-600">{errors.display_order}</span>}</label>
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        {([['logo', 'Company logo', logoPreview || editing.logo_url, setLogo], ['founder_photo', 'Founder photo', photoPreview || editing.founder_photo_url, setFounderPhoto]] as const).map(([key, label, preview, setter]) => <div key={key} className="rounded-xl border border-slate-200 bg-slate-50 p-4"><p className="mb-3 text-sm font-semibold text-[#11243a]">{label} *</p><div className="mb-3 flex h-32 items-center justify-center rounded-lg border border-slate-200 bg-white p-3">{preview ? <img src={preview} alt={`${label} preview`} className="h-full w-full object-contain" /> : <span className="text-xs text-slate-400">No image selected</span>}</div><label className="cursor-pointer text-sm font-semibold text-[#805a19] underline underline-offset-2">{preview ? "Replace image" : "Choose image"}<input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" onChange={e => setter(e.target.files?.[0] ?? null)} /></label>{errors[key] && <p className="mt-2 text-xs text-red-600">{errors[key]}</p>}</div>)}
      </div>
      <div className="flex items-center gap-3"><button disabled={busy} className="rounded-xl bg-[#11243a] px-5 py-2.5 text-sm font-bold text-white disabled:opacity-50">{busy ? "Saving…" : editing.id ? "Save changes" : "Save draft"}</button><p className="text-xs text-slate-500">New sponsors stay hidden until published.</p></div>
    </form>}

    <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm"><table className="w-full min-w-[690px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><tr><th className="px-5 py-4">Sponsor</th><th className="px-5 py-4">Event / Season</th><th className="px-5 py-4">Order</th><th className="px-5 py-4">Status</th><th className="px-5 py-4">Actions</th></tr></thead><tbody>{loading ? <tr><td colSpan={5} className="px-5 py-12 text-center text-slate-500">Loading sponsors…</td></tr> : items.length === 0 ? <tr><td colSpan={5} className="px-5 py-12 text-center text-slate-500">No sponsors yet. Add your first draft.</td></tr> : items.map(sponsor => <tr key={sponsor.id} className="border-t border-slate-100 align-middle"><td className="px-5 py-4"><div className="flex items-center gap-3">{sponsor.logo_url && <img src={sponsor.logo_url} alt="" className="h-10 w-10 rounded-lg border border-slate-100 bg-white object-contain p-1" />}<span className="font-semibold text-[#11243a]">{sponsor.business_name}</span></div></td><td className="px-5 py-4 text-slate-600">{[sponsor.event_title, sponsor.season].filter(Boolean).join(" · ") || "—"}</td><td className="px-5 py-4 text-slate-600">{sponsor.display_order}</td><td className="px-5 py-4"><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${sponsor.status === "published" ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>{sponsor.status}</span></td><td className="px-5 py-4"><div className="flex flex-wrap gap-3"><button type="button" onClick={() => start(sponsor)} className="font-semibold text-[#805a19] hover:underline">Edit</button>{sponsor.status !== "published" ? <button type="button" disabled={busy} onClick={() => void setStatus(sponsor, "publish")} className="font-semibold text-emerald-700 hover:underline disabled:opacity-50">Publish</button> : <button type="button" disabled={busy} onClick={() => void setStatus(sponsor, "unpublish")} className="font-semibold text-slate-700 hover:underline disabled:opacity-50">Unpublish</button>}{sponsor.status !== "archived" && <button type="button" disabled={busy} onClick={() => void setStatus(sponsor, "archive")} className="font-semibold text-red-600 hover:underline disabled:opacity-50">Archive</button>}</div></td></tr>)}</tbody></table></div>
  </div>;
}
