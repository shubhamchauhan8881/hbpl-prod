"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getMyVolunteerApplication, submitVolunteerApplication, VolunteerActivityInput, VolunteerApplication } from "@/src/lib/volunteer-api";

const roles = ["Exam Coordinator", "Cricket Ground Staff", "Community Outreach", "Social Media & Content", "Event Management"];
const categories = [["sports", "Sports"], ["nss_ncc", "NSS / NCC"], ["volunteering", "Volunteering"], ["competition", "Competitions"], ["event_management", "Event management"]];
const input = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm";
type Form = { full_name: string; date_of_birth: string; email: string; mobile: string; locality: string; district: string; state: string; availability: string; institution: string; qualification: string; academic_year: string; aadhaar_number: string; declaration: boolean };
const empty: Form = { full_name: "", date_of_birth: "", email: "", mobile: "", locality: "", district: "", state: "", availability: "", institution: "", qualification: "", academic_year: "", aadhaar_number: "", declaration: false };

export default function VolunteerApplyPage() {
  const [studentToken, setStudentToken] = useState("");
  const [loading, setLoading] = useState(true);
  const [existing, setExisting] = useState<VolunteerApplication | null>(null);
  const [accountEmail, setAccountEmail] = useState("");
  const [form, setForm] = useState<Form>(empty);
  const [selectedRoles, setSelectedRoles] = useState<string[]>([]);
  const [activities, setActivities] = useState<VolunteerActivityInput[]>([]);
  const [activityFiles, setActivityFiles] = useState<Record<number, File | null>>({});
  const [educationFiles, setEducationFiles] = useState<File[]>([]);
  const [photo, setPhoto] = useState<File | null>(null);
  const [signature, setSignature] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState("");
  const [aadhaarEnabled, setAadhaarEnabled] = useState(false);
  const [signatureRequired, setSignatureRequired] = useState(false);
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const currentToken = localStorage.getItem("student_token") ?? "";
    setStudentToken(currentToken);
    if (!currentToken) { setLoading(false); return; }
    getMyVolunteerApplication(currentToken).then(({ application, account_email, aadhaar_enabled, signed_declaration_enabled }) => {
      setExisting(application); setAadhaarEnabled(aadhaar_enabled); setSignatureRequired(signed_declaration_enabled);
      setAccountEmail(account_email);
      if (application) {
        setForm({ full_name: application.full_name, date_of_birth: application.date_of_birth, email: account_email || application.email,
          mobile: application.mobile, locality: application.locality, district: application.district, state: application.state,
          availability: application.availability, institution: application.institution, qualification: application.qualification,
          academic_year: String(application.academic_year), aadhaar_number: "", declaration: application.declaration });
        setSelectedRoles(application.preferred_roles); setActivities(application.activities);
      } else if (account_email) setForm((current) => ({ ...current, email: account_email }));
    }).catch((err) => setError(err instanceof Error ? err.message : "Unable to load your application."))
      .finally(() => setLoading(false));
  }, []);

  function field(key: keyof Form, value: string | boolean) { setForm((current) => ({ ...current, [key]: value })); }
  function activityField(index: number, key: keyof VolunteerActivityInput, value: string) {
    setActivities((current) => current.map((item, i) => i === index ? { ...item, [key]: value } : item));
  }
  function next() {
    setError("");
    if (step === 0 && (!form.full_name || !form.date_of_birth || !form.email || !form.mobile || !form.locality || !form.district || !form.state || !form.availability || !selectedRoles.length)) { setError("Complete all Basic Details and choose a role."); return; }
    if (step === 1 && (!form.institution || !form.qualification || !form.academic_year)) { setError("Complete your education details."); return; }
    setStep((current) => Math.min(current + 1, 3));
  }
  async function submit() {
    if (!form.declaration) { setError("Accept the declaration before submitting."); return; }
    if (!photo && !existing?.photo_ready) { setError("Upload a recent passport-style photo."); setStep(2); return; }
    if (signatureRequired && !signature && !existing?.signature_ready) { setError("Upload your declaration signature."); setStep(2); return; }
    if ([photo, signature].some((file) => file && file.size > 5 * 1024 * 1024)) { setError("Your photo or signature is over 5 MB. Choose a smaller JPG or PNG."); setStep(2); return; }
    if (educationFiles.some((file) => file.size > 10 * 1024 * 1024) || Object.values(activityFiles).some((file) => file && file.size > 10 * 1024 * 1024)) {
      setError("Each certificate must be 10 MB or smaller. Choose smaller files and submit again."); setStep(2); return;
    }
    const body = new FormData();
    Object.entries(form).forEach(([key, value]) => { if (key !== "aadhaar_number") body.append(key, String(value)); });
    if (aadhaarEnabled && form.aadhaar_number) body.append("aadhaar_number", form.aadhaar_number.replace(/[ -]/g, ""));
    body.append("preferred_roles", JSON.stringify(selectedRoles));
    body.append("activities", JSON.stringify(activities));
    if (photo) body.append("photo", photo);
    if (signature) body.append("signature", signature);
    educationFiles.forEach((file) => body.append("education_certificates", file));
    Object.entries(activityFiles).forEach(([index, file]) => { if (file) body.append(`activity_certificate_${index}`, file); });
    setBusy(true); setError("");
    try {
      const result = await submitVolunteerApplication(studentToken, body);
      setExisting(result.application);
      window.location.href = "/community/volunteer/dashboard";
    } catch (err) {
      const message = err instanceof Error ? err.message : "Unable to submit.";
      setError(message === "Failed to fetch"
        ? "Could not reach HBPL. Check your connection and tap Submit again; your form and selected files are still here."
        : message);
    }
    finally { setBusy(false); }
  }

  if (loading) return <main className="mx-auto max-w-4xl px-5 py-16">Loading application…</main>;
  if (!studentToken) return <main className="mx-auto max-w-xl px-5 py-16"><h1 className="text-2xl font-bold">Sign in to volunteer</h1><p className="mt-3 text-sm">Use your HBPL student account so your application and private documents stay linked to you.</p><Link className="mt-5 inline-block rounded-lg bg-[#142942] px-5 py-3 text-white" href="/exams/login">Sign in</Link></main>;
  if (existing && existing.status !== "correction_requested") return <main className="mx-auto max-w-3xl px-5 py-16"><h1 className="text-2xl font-bold">Application {existing.reference}</h1><p className="mt-3 text-sm">Status: {existing.status.replaceAll("_", " ")}</p><Link href="/community/volunteer/dashboard" className="mt-5 inline-block rounded-lg bg-[#142942] px-5 py-3 text-white">View application dashboard</Link></main>;

  return <main className="mx-auto max-w-4xl px-4 py-10 text-[#162b43] sm:px-6">
    <Link href="/community" className="text-xs text-slate-500">← Community Volunteers</Link>
    <h1 className="mt-4 text-3xl font-bold">Volunteer application</h1>
    <p className="mt-2 text-sm text-slate-600">{existing ? `Update ${existing.reference} and resubmit your correction.` : "Tell us how you would like to help HBPL."}</p>
    {existing?.review_reason && <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">Management requested: {existing.review_reason}</p>}
    <nav className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Application sections">{["Basic Details", "Education", "Activities & Documents", "Review & Submit"].map((label, index) => <button key={label} type="button" onClick={() => { setStep(index); setError(""); }} className={`rounded-lg px-3 py-3 text-xs font-semibold ${step === index ? "bg-[#142942] text-white" : "bg-slate-100"}`}>{index + 1}. {label}</button>)}</nav>
    {error && <p role="alert" className="mt-5 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    <div className="mt-5 rounded-2xl border bg-white p-5 shadow-sm sm:p-7">
      {step === 0 && <div className="grid gap-4 sm:grid-cols-2">
        {([["full_name", "Full name"], ["date_of_birth", "Date of birth"], ["email", "Email"], ["mobile", "Mobile number"], ["locality", "City or village"], ["district", "District"], ["state", "State"]] as const).map(([key, label]) => <label key={key} className="text-xs font-semibold">{label}<input className={input} type={key === "date_of_birth" ? "date" : key === "email" ? "email" : "text"} value={form[key]} readOnly={key === "email" && Boolean(accountEmail)} onChange={(e) => field(key, e.target.value)}/>{key === "email" && accountEmail && <span className="mt-1 block font-normal text-slate-500">Using your signed-in account email</span>}</label>)}
        <label className="text-xs font-semibold sm:col-span-2">Availability<textarea className={input} rows={3} value={form.availability} onChange={(e) => field("availability", e.target.value)}/></label>
        <fieldset className="sm:col-span-2"><legend className="text-xs font-semibold">Preferred volunteer roles</legend><div className="mt-2 grid gap-2 sm:grid-cols-2">{roles.map((role) => <label key={role} className="text-sm"><input type="checkbox" checked={selectedRoles.includes(role)} onChange={(e) => setSelectedRoles(e.target.checked ? [...selectedRoles, role] : selectedRoles.filter((item) => item !== role))}/> {role}</label>)}</div></fieldset>
      </div>}
      {step === 1 && <div className="grid gap-4 sm:grid-cols-2"><label className="text-xs font-semibold">School or college<input className={input} value={form.institution} onChange={(e) => field("institution", e.target.value)}/></label><label className="text-xs font-semibold">Current class/course or highest qualification<input className={input} value={form.qualification} onChange={(e) => field("qualification", e.target.value)}/></label><label className="text-xs font-semibold">Academic or passing year<input className={input} type="number" min={1950} max={2100} value={form.academic_year} onChange={(e) => field("academic_year", e.target.value)}/></label><label className="text-xs font-semibold sm:col-span-2">Educational certificates (PDF, JPG, PNG; up to 10 MB each)<input type="file" className="mt-2 block w-full" multiple accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setEducationFiles(Array.from(e.target.files ?? []))}/></label>{existing?.education_certificates.map((item) => <p key={item.id} className="text-xs text-slate-500">Already uploaded: {item.name}</p>)}</div>}
      {step === 2 && <div className="space-y-5"><div><h2 className="font-bold">Activities</h2><p className="text-xs text-slate-500">Add sports, NSS/NCC, volunteering, competitions, or event work. Certificates are optional.</p><button type="button" className="mt-2 rounded-lg border px-3 py-2 text-xs" onClick={() => setActivities([...activities, { category: "sports", activity: "", organizer: "", year: "", achievement: "" }])}>+ Add activity</button></div>
        {activities.map((activity, index) => <div key={index} className="grid gap-3 rounded-lg border p-3 sm:grid-cols-2"><label className="text-xs">Category<select className={input} value={activity.category} onChange={(e) => activityField(index, "category", e.target.value)}>{categories.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>{([["activity", "Activity"], ["organizer", "Organizer"], ["year", "Year"], ["achievement", "Achievement"]] as const).map(([key, label]) => <label key={key} className="text-xs">{label}<input className={input} type={key === "year" ? "number" : "text"} value={activity[key] ?? ""} onChange={(e) => activityField(index, key, e.target.value)}/></label>)}<label className="text-xs sm:col-span-2">Supporting certificate (optional)<input className="mt-2 block w-full" type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setActivityFiles({ ...activityFiles, [index]: e.target.files?.[0] ?? null })}/>{activity.certificate_name && <span>Existing: {activity.certificate_name}</span>}</label>{!activity.id && <button type="button" className="text-left text-xs text-red-700" onClick={() => { setActivities(activities.filter((_, i) => i !== index)); setActivityFiles(Object.fromEntries(Object.entries(activityFiles).filter(([key]) => Number(key) !== index).map(([key, file]) => [Number(key) > index ? Number(key) - 1 : Number(key), file]))); }}>Remove entry</button>}</div>)}
        <label className="block text-xs font-semibold">Recent passport-style photo (JPG or PNG, up to 5 MB)<input className="mt-2 block w-full" type="file" accept="image/jpeg,image/png" onChange={(e) => { const file = e.target.files?.[0] ?? null; setPhoto(file); if (file) setPhotoPreview(URL.createObjectURL(file)); }}/></label>{photoPreview && <img src={photoPreview} alt="Photo preview" className="h-32 w-28 rounded border object-cover"/>}{existing?.photo_ready && !photoPreview && <p className="text-xs text-green-700">Photo already uploaded; choose another to replace it.</p>}
        <label className="block text-xs font-semibold">Signature image {signatureRequired ? "(required for signed declaration)" : "(optional)"}<input className="mt-2 block w-full" type="file" accept="image/jpeg,image/png" onChange={(e) => setSignature(e.target.files?.[0] ?? null)}/></label><p className="text-xs text-slate-500">Your signature is collected only for a signed declaration if HBPL enables that requirement. It will not appear on the ID card.</p>
        {aadhaarEnabled ? <label className="block text-xs font-semibold">Aadhaar number (optional)<input className={input} inputMode="numeric" maxLength={18} value={form.aadhaar_number} onChange={(e) => field("aadhaar_number", e.target.value)}/>{existing?.aadhaar_last_four && <span className="mt-1 block text-slate-500">Saved: •••• {existing.aadhaar_last_four}</span>}</label> : <p className="text-xs text-slate-500">Aadhaar collection is disabled until HBPL confirms a verification purpose. No Aadhaar card upload is requested.</p>}
      </div>}
      {step === 3 && <div className="space-y-4 text-sm"><h2 className="text-lg font-bold">Review & Submit</h2><p><strong>Name:</strong> {form.full_name} · <strong>Email:</strong> {form.email}</p><p><strong>Roles:</strong> {selectedRoles.join(", ")}</p><p><strong>Education:</strong> {form.institution}, {form.qualification} ({form.academic_year})</p><p><strong>Activities:</strong> {activities.length}; <strong>new education files:</strong> {educationFiles.length}</p><p><strong>Photo:</strong> {photo?.name ?? (existing?.photo_ready ? "Already uploaded" : "Missing")}</p><label className="flex items-start gap-2 rounded-lg bg-slate-50 p-3"><input type="checkbox" checked={form.declaration} onChange={(e) => field("declaration", e.target.checked)}/><span>I confirm that the information and uploaded documents are accurate. I understand management will review this application.</span></label></div>}
      <div className="mt-7 flex justify-between border-t pt-5"><button type="button" disabled={step === 0} onClick={() => setStep(step - 1)} className="rounded-lg border px-4 py-2 text-sm disabled:opacity-40">Back</button>{step < 3 ? <button type="button" onClick={next} className="rounded-lg bg-[#142942] px-5 py-2 text-sm font-semibold text-white">Continue</button> : <button type="button" disabled={busy} onClick={() => void submit()} className="rounded-lg bg-[#142942] px-5 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Submitting…" : existing ? "Resubmit application" : "Submit application"}</button>}</div>
    </div>
  </main>;
}
