"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getMyVolunteerApplication, saveVolunteerFile, volunteerFile, VolunteerApplication } from "@/src/lib/volunteer-api";

export default function VolunteerDashboard() {
  const [application, setApplication] = useState<VolunteerApplication | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => {
    const token = localStorage.getItem("student_token") ?? "";
    setSignedIn(Boolean(token));
    if (!token) { setLoading(false); return; }
    getMyVolunteerApplication(token).then((data) => setApplication(data.application))
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load application."))
      .finally(() => setLoading(false));
  }, []);
  async function downloadCard() {
    if (!application?.volunteer_id) return;
    setBusy(true); setError("");
    try { saveVolunteerFile(await volunteerFile(localStorage.getItem("student_token") ?? "", "/api/volunteer-application/card/"), `${application.volunteer_id}.pdf`); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to download ID card."); }
    finally { setBusy(false); }
  }
  async function downloadDocument(kind: string, id?: number, filename?: string) {
    if (!application) return;
    setError("");
    try {
      const blob = await volunteerFile(localStorage.getItem("student_token") ?? "", `/api/volunteer-application/${application.id}/documents/${kind}/${id ? `${id}/` : ""}`);
      const extension = blob.type === "application/pdf" ? ".pdf" : blob.type === "image/png" ? ".png" : ".jpg";
      saveVolunteerFile(blob, filename ?? `${application.reference}-${kind}${extension}`);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to download document."); }
  }
  return <main className="mx-auto max-w-3xl px-5 py-12 text-[#162b43]"><Link href="/community" className="text-xs text-slate-500">← Community Volunteers</Link><h1 className="mt-4 text-3xl font-bold">Volunteer application</h1>
    {error && <p role="alert" className="mt-5 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    {loading ? <p className="mt-5">Loading…</p> : !signedIn ? <p className="mt-5 text-sm">Sign in to see your application. <Link href="/exams/login" className="font-semibold underline">Sign in</Link></p> : !application ? <div className="mt-6 rounded-xl border bg-white p-6"><p>No application yet.</p><Link href="/community/volunteer/apply" className="mt-4 inline-block rounded-lg bg-[#142942] px-4 py-2 text-white">Apply to volunteer</Link></div> : <div className="mt-6 space-y-5 rounded-xl border bg-white p-6 shadow-sm"><div className="flex flex-wrap justify-between gap-3"><div><p className="text-xs uppercase text-slate-500">Application reference</p><p className="text-lg font-bold">{application.reference}</p></div><span className="h-fit rounded-full bg-amber-50 px-3 py-1 text-sm font-semibold capitalize">{application.status.replaceAll("_", " ")}</span></div><p className="text-sm"><strong>Name:</strong> {application.full_name}</p><p className="text-sm"><strong>Preferred roles:</strong> {application.preferred_roles.join(", ")}</p>{application.review_reason && <p className="rounded-lg bg-amber-50 p-3 text-sm"><strong>Management note:</strong> {application.review_reason}</p>}
      <div className="border-t pt-4"><h2 className="text-sm font-bold">Your private documents</h2><div className="mt-2 flex flex-wrap gap-2 text-xs"><button className="rounded border px-3 py-2" onClick={() => void downloadDocument("photo")}>Photo</button>{application.signature_ready && <button className="rounded border px-3 py-2" onClick={() => void downloadDocument("signature")}>Signature</button>}{application.education_certificates.map((file) => <button key={file.id} className="rounded border px-3 py-2" onClick={() => void downloadDocument("education", file.id, file.name)}>{file.name}</button>)}{application.activities.filter((item) => item.certificate_name).map((item) => <button key={item.id} className="rounded border px-3 py-2" onClick={() => void downloadDocument("activity", item.id, item.certificate_name)}>Activity: {item.activity}</button>)}</div></div>
      {application.status === "correction_requested" && <Link href="/community/volunteer/apply" className="inline-block rounded-lg bg-[#142942] px-4 py-2 text-sm font-semibold text-white">Make corrections and resubmit</Link>}
      {application.status === "approved" && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4"><p className="font-bold">Volunteer ID: {application.volunteer_id}</p><p className="mt-1 text-sm">Approved role: {application.approved_role}</p><p className="mt-1 text-xs">ID card: {application.card_status} · Approval email: {application.approval_email_status}</p>{application.card_status === "ready" && <button type="button" disabled={busy} onClick={() => void downloadCard()} className="mt-4 rounded-lg bg-[#142942] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Downloading…" : "Download Volunteer ID Card"}</button>}</div>}
    </div>}
  </main>;
}
