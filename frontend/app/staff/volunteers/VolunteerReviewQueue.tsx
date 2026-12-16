"use client";

import { useCallback, useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import { downloadStaffVolunteerCard, getStaffVolunteerApplications, getStaffVolunteerEnquiries, reviewVolunteerApplication, saveVolunteerFile, volunteerFile, VolunteerApplication, VolunteerEnquiry } from "@/src/lib/volunteer-api";

const button = "rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold disabled:opacity-50";

export default function VolunteerReviewQueue() {
  const [enquiries, setEnquiries] = useState<VolunteerEnquiry[]>([]);
  const [items, setItems] = useState<VolunteerApplication[]>([]);
  const [selected, setSelected] = useState<VolunteerApplication | null>(null);
  const [reason, setReason] = useState("");
  const [role, setRole] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = useCallback(async () => {
    try { const [applications, messages] = await Promise.all([getStaffVolunteerApplications(token()), getStaffVolunteerEnquiries(token())]); setItems(applications); setEnquiries(messages); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to load volunteer applications."); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  async function action(name: string) {
    if (!selected) return;
    if ((name === "correction_requested" || name === "rejected") && !reason.trim()) { setError("Enter a reason for this decision."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      const updated = await reviewVolunteerApplication(token(), selected.id, name, { reason, approved_role: role });
      setSelected(updated); setNotice(`${updated.reference}: ${name.replaceAll("_", " ")}.`); setReason(""); await load();
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to save review."); }
    finally { setBusy(false); }
  }
  async function document(kind: string, id?: number, filename?: string) {
    if (!selected) return;
    setError("");
    try {
      const path = `/api/volunteer-application/${selected.id}/documents/${kind}/${id ? `${id}/` : ""}`;
      const blob = await volunteerFile(token(), path);
      const extension = blob.type === "application/pdf" ? ".pdf" : blob.type === "image/png" ? ".png" : ".jpg";
      saveVolunteerFile(blob, filename ?? `${selected.reference}-${kind}${id ? `-${id}` : ""}${extension}`);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to open document."); }
  }
  async function downloadIdCard() {
    if (!selected) return;
    setError("");
    try {
      const blob = await downloadStaffVolunteerCard(token(), selected.id);
      saveVolunteerFile(blob, `${selected.volunteer_id ?? selected.reference}-ID-card.pdf`);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to download volunteer ID card."); }
  }
  return <div className="space-y-5"><section className="rounded-2xl border border-slate-200 bg-white p-5"><div className="flex items-center justify-between"><div><h2 className="text-lg font-bold">Join Us enquiries</h2><p className="text-xs text-slate-500">{enquiries.length} messages received</p></div><button className={button} onClick={() => void load()}>Refresh</button></div><div className="mt-4 divide-y">{enquiries.length ? enquiries.map((item) => <article key={item.id} className="py-3 text-xs"><div className="flex flex-wrap justify-between gap-2"><strong>{item.full_name}</strong><time className="text-slate-500">{new Date(item.created_at).toLocaleString()}</time></div><p className="mt-1">{item.email}{item.mobile ? ` · ${item.mobile}` : ""}</p>{item.message && <p className="mt-2 whitespace-pre-wrap text-slate-600">{item.message}</p>}</article>) : <p className="py-4 text-xs text-slate-500">No join-us enquiries yet.</p>}</div></section><section className="rounded-2xl border border-slate-200 bg-white p-5"><div className="flex items-center justify-between"><div><h2 className="text-lg font-bold">Existing volunteer applications</h2><p className="text-xs text-slate-500">Legacy application review records</p></div></div>
    {error && <p role="alert" className="mt-3 rounded bg-red-50 p-3 text-xs text-red-700">{error}</p>}{notice && <p role="status" className="mt-3 rounded bg-green-50 p-3 text-xs text-green-700">{notice}</p>}
    <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(230px,1fr)_minmax(0,2fr)]"><div className="max-h-[470px] space-y-2 overflow-auto">{items.length ? items.map((item) => <button key={item.id} type="button" onClick={() => { setSelected(item); setRole(item.preferred_roles[0] ?? ""); setReason(""); }} className={`w-full rounded-lg border p-3 text-left text-xs ${selected?.id === item.id ? "border-blue-500 bg-blue-50" : "border-slate-200"}`}><span className="font-bold">{item.reference}</span><span className="ml-2 capitalize text-slate-500">{item.status.replaceAll("_", " ")}</span><span className="mt-1 block">{item.full_name}</span></button>) : <p className="text-xs text-slate-500">No volunteer applications yet.</p>}</div>
      {selected && <div className="space-y-3 rounded-xl border p-4 text-xs"><div className="flex flex-wrap justify-between gap-2"><div><h3 className="text-base font-bold">{selected.full_name}</h3><p>{selected.reference} · {selected.status.replaceAll("_", " ")}</p></div><p>Card: {selected.card_status} · Email: {selected.approval_email_status}</p></div><p><strong>DOB:</strong> {selected.date_of_birth} · <strong>Email:</strong> {selected.email} · <strong>Mobile:</strong> {selected.mobile}</p><p><strong>Location:</strong> {selected.locality}, {selected.district}, {selected.state}</p><p><strong>Availability:</strong> {selected.availability}</p><p><strong>Education:</strong> {selected.institution}, {selected.qualification} ({selected.academic_year})</p><p><strong>Preferred roles:</strong> {selected.preferred_roles.join(", ")}</p>{selected.aadhaar_last_four && <p><strong>Aadhaar:</strong> •••• {selected.aadhaar_last_four}</p>}
        <div className="flex flex-wrap gap-2"><button className={button} onClick={() => void document("photo")}>Photo</button>{selected.signature_ready && <button className={button} onClick={() => void document("signature")}>Signature</button>}{selected.education_certificates.map((file) => <button key={file.id} className={button} onClick={() => void document("education", file.id, file.name)}>Education: {file.name}</button>)}</div>
        <div><h4 className="font-bold">Activities</h4>{selected.activities.length ? selected.activities.map((item) => <p key={item.id} className="mt-1 rounded bg-slate-50 p-2">{item.category}: {item.activity} · {item.organizer} · {item.year} · {item.achievement}{item.certificate_name && <button className="ml-2 font-bold text-blue-700 underline" onClick={() => void document("activity", item.id, item.certificate_name)}>Open certificate</button>}</p>) : <p className="text-slate-500">No activities listed.</p>}</div>
        {selected.review_reason && <p className="rounded bg-amber-50 p-2">Review reason: {selected.review_reason}</p>}{selected.card_error && <p className="rounded bg-red-50 p-2">Card: {selected.card_error}</p>}{selected.approval_email_error && <p className="rounded bg-red-50 p-2">Email: {selected.approval_email_error}</p>}
        {selected.status === "submitted" && <><label className="block">Review reason for correction or rejection<textarea className="mt-1 w-full rounded border p-2" rows={2} value={reason} onChange={(e) => setReason(e.target.value)}/></label><label className="block">Approved role<select className="ml-2 rounded border p-2" value={role} onChange={(e) => setRole(e.target.value)}>{selected.preferred_roles.map((item) => <option key={item} value={item}>{item}</option>)}</select></label><div className="flex flex-wrap gap-2"><button disabled={busy} className={button} onClick={() => void action("correction_requested")}>Request corrections</button><button disabled={busy} className={button} onClick={() => void action("rejected")}>Reject</button><button disabled={busy} className="rounded-lg bg-[#142942] px-3 py-2 text-xs font-semibold text-white disabled:opacity-50" onClick={() => void action("approve")}>Approve & generate ID card</button></div></>}
        {selected.status === "approved" && <div className="flex flex-wrap gap-2">{selected.card_status === "ready" && <button className={button} onClick={() => void downloadIdCard()}>Download ID card PDF</button>}{selected.card_status === "failed" && <button disabled={busy} className={button} onClick={() => void action("retry_pdf")}>Retry ID card</button>}{["failed", "queued"].includes(selected.approval_email_status) && selected.card_status === "ready" && <button disabled={busy} className={button} onClick={() => void action("retry_email")}>Retry approval email</button>}</div>}
      </div>}
    </div>
  </section></div>;
}
