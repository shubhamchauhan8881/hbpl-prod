"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import {
  downloadStaffExamDutyCardsA4,
  ExamCentre,
  fetchStaffExamCentres,
  fetchStaffExamDutyApplications,
  fetchStaffExams,
  issueStaffExamDutyCard,
  ManagedExam,
  StaffExamDutyApplication,
} from "@/src/lib/exams-api";

const input = "mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 outline-none focus:border-[#a36d17] focus:ring-2 focus:ring-[#a36d17]/15";
const label = "block text-[10px] font-semibold text-slate-500";

function centreAddress(centre: ExamCentre) {
  return [centre.address, centre.city, centre.district, centre.state, centre.postal_code].filter(Boolean).join(", ");
}

export default function ExamDutyStaffPage() {
  const [exams, setExams] = useState<ManagedExam[]>([]);
  const [centres, setCentres] = useState<ExamCentre[]>([]);
  const [selectedExamId, setSelectedExamId] = useState("");
  const [applications, setApplications] = useState<StaffExamDutyApplication[]>([]);
  const [loading, setLoading] = useState(true);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    Promise.all([fetchStaffExams(token()), fetchStaffExamCentres(token())])
      .then(([examItems, centreItems]) => {
        setExams(examItems);
        setCentres(centreItems);
        if (examItems.length) setSelectedExamId(String(examItems[0].id));
      })
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Unable to load exams and centres."))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedExamId) { setApplications([]); return; }
    setLoading(true);
    setError("");
    fetchStaffExamDutyApplications(token(), Number(selectedExamId))
      .then(setApplications)
      .catch((caught) => setError(caught instanceof Error ? caught.message : "Unable to load duty applications."))
      .finally(() => setLoading(false));
  }, [selectedExamId]);

  const selectedExam = exams.find((exam) => String(exam.id) === selectedExamId) ?? null;
  const availableCentres = useMemo(
    () => centres.filter((centre) => centre.is_active && selectedExam?.centre_ids.includes(centre.id)),
    [centres, selectedExam],
  );
  const issuedCount = applications.filter((application) => application.status === "issued").length;

  function updateApplication(id: number, update: Partial<StaffExamDutyApplication>) {
    setApplications((current) => current.map((application) => application.id === id ? { ...application, ...update } : application));
  }

  function chooseCentre(application: StaffExamDutyApplication, centreId: string) {
    const centre = availableCentres.find((item) => item.id === Number(centreId));
    updateApplication(application.id, {
      assigned_centre_id: centre?.id ?? null,
      assigned_school_name: centre?.name ?? "",
      assigned_centre_address: centre ? centreAddress(centre) : "",
    });
  }

  async function issueCard(application: StaffExamDutyApplication) {
    if (!application.assigned_centre_id) return;
    setSavingId(application.id); setError(""); setNotice("");
    try {
      const updated = await issueStaffExamDutyCard(token(), application.id, {
        centre_id: application.assigned_centre_id,
        room_number: application.room_number,
        centre_address: application.assigned_centre_address,
      });
      setApplications((current) => current.map((item) => item.id === updated.id ? updated : item));
      setNotice(updated.email_status === "sent"
        ? `Final ID card assigned and emailed to ${updated.full_name}.`
        : `ID card created for ${updated.full_name}, but email delivery failed. ${updated.email_error || "Check SMTP settings, then retry."}`);
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Unable to assign and email this ID card."); }
    finally { setSavingId(null); }
  }

  async function downloadAllCards() {
    if (!selectedExamId) return;
    setDownloading(true); setError("");
    try {
      const blob = await downloadStaffExamDutyCardsA4(token(), Number(selectedExamId));
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `HBPL-exam-duty-cards-${selectedExam?.slug ?? selectedExamId}-A4.pdf`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Unable to download the A4 card sheet."); }
    finally { setDownloading(false); }
  }

  return <div className="mx-auto max-w-7xl space-y-5">
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div><p className="text-[10px] font-bold uppercase tracking-[.17em] text-[#a36d17]">Staff management</p><h1 className="mt-1 font-heading text-2xl font-extrabold text-[#172438]">Exam duty staff</h1><p className="mt-1 max-w-2xl text-xs leading-5 text-slate-500">Assign each applicant to an exam school and room. The final ID card is created and emailed after assignment.</p></div>
      <button type="button" disabled={!issuedCount || downloading} onClick={() => void downloadAllCards()} className="rounded-xl bg-[#172438] px-4 py-3 text-xs font-bold text-white disabled:cursor-not-allowed disabled:opacity-45">{downloading ? "Preparing A4 PDF…" : `Download all issued ID cards · A4 (${issuedCount})`}</button>
    </header>

    {(error || notice) && <div role={error ? "alert" : "status"} className={`rounded-xl px-4 py-3 text-xs ${error ? "border border-red-200 bg-red-50 text-red-700" : "border border-emerald-200 bg-emerald-50 text-emerald-800"}`}>{error || notice}{(error || notice).toLowerCase().includes("smtp") && <> <Link href="/staff/email-test" className="ml-1 font-bold underline">Configure SMTP settings</Link></>}</div>}

    <section className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <label className={`${label} w-full max-w-md`}>Examination<select className={input} value={selectedExamId} onChange={(event) => setSelectedExamId(event.target.value)}><option value="">Select an examination</option>{exams.map((exam) => <option key={exam.id} value={exam.id}>{exam.name}{exam.session?.name ? ` · ${exam.session.name}` : ""}</option>)}</select></label>
        <p className="text-xs text-slate-500">{applications.length} applicants · {issuedCount} cards issued</p>
      </div>
      {selectedExam && availableCentres.length === 0 && <p className="mt-4 rounded-lg bg-amber-50 p-3 text-xs text-amber-900">No active centres are assigned to this examination. Add the centre in the exam’s settings. <Link className="font-bold underline" href={`/staff/exams/${selectedExam.id}/edit`}>Edit this examination and assign its centre</Link>.</p>}
    </section>

    {loading ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">Loading duty applications…</div> : !selectedExamId ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">Select an exam to view its duty applicants.</div> : applications.length === 0 ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">No teacher duty applications for this examination yet.</div> : <div className="space-y-4">{applications.map((application) => <article key={application.id} className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4"><div><h2 className="font-heading text-base font-extrabold text-[#172438]">{application.full_name}</h2><p className="mt-1 text-xs text-slate-600">{application.email} · {application.mobile}</p><p className="mt-1 text-[11px] text-slate-500">{application.institution} · {application.designation} · {application.qualification} · {application.experience_years} years experience</p><p className="mt-1 text-[11px] font-semibold text-slate-600">{application.duty_role_label} · {application.exam.name}</p></div><div className="flex flex-wrap gap-2 text-[10px] font-semibold"><span className={`rounded-full px-2.5 py-1 ${application.status === "issued" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800"}`}>{application.status === "issued" ? `Issued · ${application.duty_id}` : "Awaiting centre and room"}</span>{application.status === "issued" && <span className={`rounded-full px-2.5 py-1 ${application.email_status === "sent" ? "bg-blue-50 text-blue-700" : "bg-red-50 text-red-700"}`}>Email {application.email_status}</span>}</div></div>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1.1fr_.7fr_1.5fr_auto] lg:items-end">
        <label className={label}>Assigned school / centre<select className={input} value={application.assigned_centre_id ?? ""} onChange={(event) => chooseCentre(application, event.target.value)}><option value="">Choose an exam centre</option>{availableCentres.map((centre) => <option key={centre.id} value={centre.id}>{centre.name}</option>)}</select></label>
        <label className={label}>Room number<input className={input} maxLength={80} value={application.room_number} onChange={(event) => updateApplication(application.id, { room_number: event.target.value })} placeholder="e.g. Room 04" /></label>
        <label className={label}>Centre address<textarea className={input} rows={2} maxLength={2000} value={application.assigned_centre_address} onChange={(event) => updateApplication(application.id, { assigned_centre_address: event.target.value })} placeholder="Full address printed on the ID card" /></label>
        <button type="button" disabled={savingId === application.id || !availableCentres.length || !application.assigned_centre_id || !application.room_number.trim() || !application.assigned_centre_address.trim()} onClick={() => void issueCard(application)} className="rounded-lg bg-[#a36d17] px-4 py-2.5 text-xs font-bold text-white disabled:cursor-not-allowed disabled:opacity-45">{savingId === application.id ? "Generating & emailing…" : application.status === "issued" ? "Save assignment & resend card" : "Assign & email final card"}</button>
      </div>
      {application.email_error && <p className="mt-3 text-[11px] text-red-700">{application.email_error}{application.email_error.toLowerCase().includes("smtp") && <> <Link href="/staff/email-test" className="font-bold underline">Configure SMTP settings</Link></>}</p>}
    </article>)}</div>}
  </div>;
}
