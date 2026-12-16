"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { submitPublicVolunteerApplication, VolunteerActivityInput } from "@/src/lib/volunteer-api";

const roles = ["Exam Coordinator", "Cricket Ground Staff", "Community Outreach", "Social Media & Content", "Event Management"];
const categories = [["sports", "Sports"], ["nss_ncc", "NSS / NCC"], ["volunteering", "Volunteering"], ["competition", "Competitions"], ["event_management", "Event management"]];
const input = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm";
type Form = { full_name: string; date_of_birth: string; email: string; mobile: string; locality: string; district: string; state: string; availability: string; institution: string; qualification: string; academic_year: string; declaration: boolean };
const empty: Form = { full_name: "", date_of_birth: "", email: "", mobile: "", locality: "", district: "", state: "", availability: "", institution: "", qualification: "", academic_year: "", declaration: false };

export default function VolunteerApplyPage() {
  const [form, setForm] = useState<Form>(empty);
  const [selectedRoles, setSelectedRoles] = useState<string[]>([]);
  const [activities, setActivities] = useState<VolunteerActivityInput[]>([]);
  const [activityFiles, setActivityFiles] = useState<Record<number, File | null>>({});
  const [educationFiles, setEducationFiles] = useState<File[]>([]);
  const [photo, setPhoto] = useState<File | null>(null);
  const [signature, setSignature] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState("");
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reference, setReference] = useState("");

  function field(key: keyof Form, value: string | boolean) { setForm((current) => ({ ...current, [key]: value })); }
  function activityField(index: number, key: keyof VolunteerActivityInput, value: string) {
    setActivities((current) => current.map((item, i) => i === index ? { ...item, [key]: value } : item));
  }
  function next() {
    setError("");
    if (step === 0 && (!form.full_name || !form.date_of_birth || !form.email || !form.mobile || !form.locality || !form.district || !form.state || !form.availability || !selectedRoles.length)) { setError("Complete the basic details and choose at least one role."); return; }
    if (step === 1 && (!form.institution || !form.qualification || !form.academic_year)) { setError("Complete the education details."); return; }
    setStep((current) => Math.min(current + 1, 3));
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!form.declaration) { setError("Accept the declaration before submitting."); return; }
    if (!photo) { setError("Upload a recent passport-style photo."); setStep(2); return; }
    if ([photo, signature].some((file) => file && file.size > 5 * 1024 * 1024)) { setError("Your photo or signature is over 5 MB. Choose a smaller JPG or PNG."); setStep(2); return; }
    if (educationFiles.some((file) => file.size > 10 * 1024 * 1024) || Object.values(activityFiles).some((file) => file && file.size > 10 * 1024 * 1024)) {
      setError("Each certificate must be 10 MB or smaller. Choose smaller files and submit again."); setStep(2); return;
    }
    const body = new FormData();
    Object.entries(form).forEach(([key, value]) => body.append(key, String(value)));
    body.append("preferred_roles", JSON.stringify(selectedRoles));
    body.append("activities", JSON.stringify(activities));
    body.append("photo", photo);
    if (signature) body.append("signature", signature);
    educationFiles.forEach((file) => body.append("education_certificates", file));
    Object.entries(activityFiles).forEach(([index, file]) => { if (file) body.append(`activity_certificate_${index}`, file); });
    setBusy(true); setError("");
    try {
      const result = await submitPublicVolunteerApplication(body);
      setReference(result.reference);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to submit.";
      setError(message === "Failed to fetch" ? "Could not reach HBPL. Check your connection and try again; your form and selected files are still here." : message);
    } finally { setBusy(false); }
  }

  if (reference) return <main className="mx-auto max-w-2xl px-5 py-12 text-[#162b43]"><Link href="/community" className="text-xs text-slate-500">← Community Volunteers</Link><section role="status" className="mt-6 rounded-2xl border border-emerald-200 bg-emerald-50 p-6"><p className="text-xs font-bold uppercase tracking-wider text-emerald-800">Application received</p><h1 className="mt-2 text-2xl font-bold">Thank you, {form.full_name}.</h1><p className="mt-2 text-sm text-emerald-900">Your volunteer application is with the HBPL team for review.</p><p className="mt-4 rounded-lg bg-white/70 p-3 text-sm"><strong>Reference:</strong> {reference}</p><p className="mt-3 text-xs text-emerald-800">Keep this reference for your records. If approved, HBPL will generate your volunteer ID card and send it to {form.email}.</p></section></main>;

  return <main className="mx-auto max-w-4xl px-4 py-10 text-[#162b43] sm:px-6">
    <Link href="/community" className="text-xs text-slate-500">← Community Volunteers</Link>
    <h1 className="mt-4 text-3xl font-bold">Volunteer application</h1>
    <p className="mt-2 text-sm text-slate-600">Tell us how you would like to help HBPL. No student account is required.</p>
    <nav className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Application sections">{["Basic Details", "Education", "Activities & Documents", "Review & Submit"].map((label, index) => <button key={label} type="button" onClick={() => { setStep(index); setError(""); }} className={`rounded-lg px-3 py-3 text-xs font-semibold ${step === index ? "bg-[#142942] text-white" : "bg-slate-100"}`}>{index + 1}. {label}</button>)}</nav>
    {error && <p role="alert" className="mt-5 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    <form onSubmit={(event) => void submit(event)} className="mt-5 rounded-2xl border bg-white p-5 shadow-sm sm:p-7">
      {step === 0 && <div className="grid gap-4 sm:grid-cols-2">
        {(["full_name", "date_of_birth", "email", "mobile", "locality", "district", "state"] as const).map((key) => { const label = { full_name: "Full name", date_of_birth: "Date of birth", email: "Email", mobile: "Mobile number", locality: "City or village", district: "District", state: "State" }[key]; return <label key={key} className="text-xs font-semibold">{label}<input className={input} required type={key === "date_of_birth" ? "date" : key === "email" ? "email" : key === "mobile" ? "tel" : "text"} value={form[key]} onChange={(event) => field(key, event.target.value)}/></label>; })}
        <label className="text-xs font-semibold sm:col-span-2">Availability<textarea className={input} rows={3} required maxLength={1000} value={form.availability} onChange={(event) => field("availability", event.target.value)}/></label>
        <fieldset className="sm:col-span-2"><legend className="text-xs font-semibold">Preferred volunteer roles</legend><div className="mt-2 grid gap-2 sm:grid-cols-2">{roles.map((role) => <label key={role} className="text-sm"><input type="checkbox" checked={selectedRoles.includes(role)} onChange={(event) => setSelectedRoles(event.target.checked ? [...selectedRoles, role] : selectedRoles.filter((item) => item !== role))}/> {role}</label>)}</div></fieldset>
      </div>}
      {step === 1 && <div className="grid gap-4 sm:grid-cols-2"><label className="text-xs font-semibold">School or college<input className={input} required value={form.institution} onChange={(event) => field("institution", event.target.value)}/></label><label className="text-xs font-semibold">Current class/course or highest qualification<input className={input} required value={form.qualification} onChange={(event) => field("qualification", event.target.value)}/></label><label className="text-xs font-semibold">Academic or passing year<input className={input} required type="number" min={1950} max={2100} value={form.academic_year} onChange={(event) => field("academic_year", event.target.value)}/></label><label className="text-xs font-semibold sm:col-span-2">Education certificates (PDF, JPG, PNG; up to 10 MB each)<input type="file" className="mt-2 block w-full" multiple accept=".pdf,.jpg,.jpeg,.png" onChange={(event) => setEducationFiles(Array.from(event.target.files ?? []))}/></label></div>}
      {step === 2 && <div className="space-y-5"><div><h2 className="font-bold">Activities</h2><p className="text-xs text-slate-500">Add sports, NSS/NCC, volunteering, competitions, or event work. Certificates are optional.</p><button type="button" className="mt-2 rounded-lg border px-3 py-2 text-xs" onClick={() => setActivities((items) => [...items, { category: "sports", activity: "", organizer: "", year: "", achievement: "" }])}>+ Add activity</button></div>
        {activities.map((activity, index) => <div key={index} className="grid gap-3 rounded-lg border p-3 sm:grid-cols-2"><label className="text-xs">Category<select className={input} value={activity.category} onChange={(event) => activityField(index, "category", event.target.value)}>{categories.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>{([ ["activity", "Activity"], ["organizer", "Organizer"], ["year", "Year"], ["achievement", "Achievement"] ] as const).map(([key, label]) => <label key={key} className="text-xs">{label}<input className={input} type={key === "year" ? "number" : "text"} value={activity[key] ?? ""} onChange={(event) => activityField(index, key, event.target.value)}/></label>)}<label className="text-xs sm:col-span-2">Supporting certificate (optional)<input className="mt-2 block w-full" type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(event) => setActivityFiles((items) => ({ ...items, [index]: event.target.files?.[0] ?? null }))}/></label><button type="button" className="text-left text-xs text-red-700" onClick={() => { setActivities((items) => items.filter((_, i) => i !== index)); setActivityFiles((items) => Object.fromEntries(Object.entries(items).filter(([key]) => Number(key) !== index).map(([key, file]) => [Number(key) > index ? Number(key) - 1 : Number(key), file]))); }}>Remove activity</button></div>)}
        <label className="block text-xs font-semibold">Recent passport-style photo (JPG or PNG, up to 5 MB)<input className="mt-2 block w-full" required type="file" accept="image/jpeg,image/png" onChange={(event) => { const file = event.target.files?.[0] ?? null; setPhoto(file); if (file) setPhotoPreview(URL.createObjectURL(file)); }}/></label>{photoPreview && <img src={photoPreview} alt="Photo preview" className="h-32 w-28 rounded border object-cover"/>}
        <label className="block text-xs font-semibold">Signature image (optional)<input className="mt-2 block w-full" type="file" accept="image/jpeg,image/png" onChange={(event) => setSignature(event.target.files?.[0] ?? null)}/></label>
      </div>}
      {step === 3 && <div className="space-y-4 text-sm"><h2 className="text-lg font-bold">Review & Submit</h2><p><strong>Name:</strong> {form.full_name} · <strong>Email:</strong> {form.email}</p><p><strong>Roles:</strong> {selectedRoles.join(", ") || "Choose at least one role"}</p><p><strong>Education:</strong> {form.institution}, {form.qualification} ({form.academic_year})</p><p><strong>Activities:</strong> {activities.length}; <strong>education files:</strong> {educationFiles.length}</p><p><strong>Photo:</strong> {photo?.name ?? "Missing"}</p><label className="flex items-start gap-2 rounded-lg bg-slate-50 p-3"><input type="checkbox" checked={form.declaration} onChange={(event) => field("declaration", event.target.checked)}/><span>I confirm that the information and uploaded documents are accurate. I understand management will review this application.</span></label></div>}
      <div className="mt-7 flex justify-between border-t pt-5"><button type="button" disabled={step === 0 || busy} onClick={() => setStep((current) => current - 1)} className="rounded-lg border px-4 py-2 text-sm disabled:opacity-40">Back</button>{step < 3 ? <button type="button" onClick={next} className="rounded-lg bg-[#142942] px-5 py-2 text-sm font-semibold text-white">Continue</button> : <button type="submit" disabled={busy} className="rounded-lg bg-[#142942] px-5 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Submitting…" : "Submit application"}</button>}</div>
    </form>
  </main>;
}
