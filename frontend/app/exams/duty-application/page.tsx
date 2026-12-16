"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { ExamDutyApplicationResponse, fetchPublicExams, ManagedExam, submitExamDutyApplication } from "@/src/lib/exams-api";

const input = "mt-1.5 w-full rounded-xl border border-[#d8dce2] bg-white px-4 py-3 text-sm outline-none focus:border-[#a36d17] focus:ring-2 focus:ring-[#a36d17]/15";
const label = "block text-xs font-semibold text-[#344258]";

export default function ExamDutyApplicationPage() {
  const [exams, setExams] = useState<ManagedExam[]>([]);
  const [examLoading, setExamLoading] = useState(true);
  const [examError, setExamError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ExamDutyApplicationResponse | null>(null);

  useEffect(() => {
    fetchPublicExams()
      .then((items) => {
        setExams(items);
        if (!items.length) setExamError("No published examinations are available for duty applications right now.");
      })
      .catch((caught) => setExamError(caught instanceof Error ? caught.message : "Unable to load examinations."))
      .finally(() => setExamLoading(false));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    const form = new FormData(event.currentTarget);
    form.set("declaration", "true");
    try {
      setResult(await submitExamDutyApplication(form));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to submit your duty application.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="min-h-[70vh] bg-[#f4f3ee] px-5 py-10 text-[#172438] sm:py-14">
    <div className="mx-auto max-w-3xl">
      <Link href="/exams" className="text-xs font-semibold text-[#687486] hover:text-[#8c5b10]">← Back to Exam Portal</Link>
      <header className="mt-5 rounded-3xl bg-[#172438] p-6 text-white sm:p-9">
        <p className="text-[10px] font-bold uppercase tracking-[.2em] text-[#dfb75f]">HBPL Examination Team</p>
        <h1 className="mt-3 font-heading text-3xl font-extrabold sm:text-4xl">Apply for Exam Duty</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-white/70">Teachers can apply as an invigilator, centre supervisor, or exam support staff. After staff assign your school and room, your final duty ID card PDF will be emailed to you.</p>
      </header>

      {result ? <section role="status" className="mt-6 rounded-2xl border border-emerald-200 bg-white p-6 shadow-sm sm:p-8">
        <p className="text-[10px] font-bold uppercase tracking-[.16em] text-emerald-700">Application received</p>
        <h2 className="mt-2 text-xl font-extrabold">Application received · #{result.application_id}</h2>
        <p className="mt-3 text-sm leading-6 text-[#586679]">{result.detail}</p>
        <Link href="/exams" className="mt-5 inline-flex rounded-xl bg-[#172438] px-5 py-3 text-sm font-bold text-white">Return to Exams</Link>
      </section> : <form onSubmit={submit} className="mt-6 space-y-6 rounded-2xl border border-[#e3e1d9] bg-white p-5 shadow-sm sm:p-8">
        {examError && <p role="alert" className="rounded-xl bg-amber-50 p-4 text-sm text-amber-900">{examError}</p>}
        {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">{error}</p>}
        <section>
          <h2 className="font-heading text-lg font-extrabold">Your details</h2>
          <p className="mt-1 text-xs text-[#7c8793]">Enter the contact details where we can send your duty ID card.</p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <label className={label}>Full name<input name="full_name" required maxLength={200} autoComplete="name" className={input} placeholder="As it should appear on the ID card" /></label>
            <label className={label}>Email address<input name="email" type="email" required maxLength={254} autoComplete="email" className={input} placeholder="you@example.com" /></label>
            <label className={label}>Mobile number<input name="mobile" type="tel" required minLength={7} maxLength={20} autoComplete="tel" className={input} placeholder="Phone number" /></label>
            <label className={label}>School / institution<input name="institution" required maxLength={200} className={input} placeholder="School or college name" /></label>
            <label className={label}>Current designation<input name="designation" required maxLength={120} className={input} placeholder="e.g. PGT Mathematics" /></label>
            <label className={label}>Highest qualification<input name="qualification" required maxLength={160} className={input} placeholder="e.g. M.Sc., B.Ed." /></label>
            <label className={label}>Teaching experience (years)<input name="experience_years" type="number" required min={0} max={60} step={1} defaultValue={0} className={input} /></label>
            <label className={label}>District<input name="district" required maxLength={120} autoComplete="address-level2" className={input} /></label>
            <label className={label}>State<input name="state" required maxLength={120} autoComplete="address-level1" className={input} /></label>
            <label className={label}>Examination<select name="exam" required defaultValue="" disabled={examLoading || exams.length === 0} className={input}><option value="">{examLoading ? "Loading examinations…" : "Select an examination"}</option>{exams.map((exam) => <option key={exam.id} value={exam.id}>{exam.name}{exam.session?.name ? ` · ${exam.session.name}` : ""}</option>)}</select></label>
            <label className={label}>Preferred duty<select name="duty_role" required defaultValue="" className={input}><option value="" disabled>Select a role</option><option value="invigilator">Invigilator</option><option value="centre_supervisor">Centre supervisor</option><option value="exam_support">Examination support</option></select></label>
          </div>
        </section>
        <section className="border-t border-[#efeee9] pt-5">
          <h2 className="font-heading text-lg font-extrabold">ID card documents</h2>
          <p className="mt-1 text-xs text-[#7c8793]">Upload clear images. JPG, PNG, or WebP; photo up to 5 MB and signature up to 2 MB.</p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <label className={label}>Recent passport-style photo<input name="photo" type="file" required accept="image/jpeg,image/png,image/webp" className={`${input} file:mr-3 file:rounded-lg file:border-0 file:bg-[#f3f1eb] file:px-3 file:py-2 file:text-xs file:font-semibold`} /></label>
            <label className={label}>Signature image<input name="signature" type="file" required accept="image/jpeg,image/png,image/webp" className={`${input} file:mr-3 file:rounded-lg file:border-0 file:bg-[#f3f1eb] file:px-3 file:py-2 file:text-xs file:font-semibold`} /></label>
          </div>
        </section>
        <label className="flex items-start gap-3 rounded-xl bg-[#f7f6f1] p-4 text-xs leading-5 text-[#586679]"><input type="checkbox" required className="mt-1 accent-[#a36d17]" /><span>I confirm these details are accurate and I consent to HBPL using my photo and signature to create and email my exam duty ID card.</span></label>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#efeee9] pt-5"><p className="max-w-sm text-[11px] leading-5 text-[#7c8793]">Your PDF ID card is generated after submission and sent to your email.</p><button type="submit" disabled={busy || examLoading || exams.length === 0} className="rounded-xl bg-[#a36d17] px-6 py-3 text-sm font-bold text-white transition hover:bg-[#8c5b10] disabled:cursor-wait disabled:opacity-50">{busy ? "Submitting & sending ID…" : "Submit & Email My ID Card"}</button></div>
      </form>}
    </div>
  </main>;
}
