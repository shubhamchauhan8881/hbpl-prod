"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { submitVolunteerEnquiry } from "@/src/lib/volunteer-api";

type Enquiry = { full_name: string; email: string; mobile: string; message: string };

export default function VolunteerEnquiryPage() {
  const [form, setForm] = useState<Enquiry>({ full_name: "", email: "", mobile: "", message: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);

  function update(key: keyof Enquiry, value: string) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await submitVolunteerEnquiry(form);
      setSent(true);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to send your message right now.");
    } finally {
      setBusy(false);
    }
  }

  const input = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm";
  return <main className="mx-auto max-w-2xl px-5 py-12 text-[#162b43]">
    <Link href="/community" className="text-xs text-slate-500">← Community Volunteers</Link>
    <h1 className="mt-4 text-3xl font-bold">Join HBPL</h1>
    <p className="mt-2 text-sm text-slate-600">Interested in helping out? Send us a message and our team will get in touch.</p>
    {sent ? <section role="status" className="mt-7 rounded-xl border border-emerald-200 bg-emerald-50 p-6">
      <h2 className="font-bold text-emerald-900">Thanks for reaching out.</h2>
      <p className="mt-2 text-sm text-emerald-800">We received your enquiry. The HBPL team will contact you.</p>
    </section> : <form onSubmit={(event) => void submit(event)} className="mt-7 space-y-4 rounded-2xl border bg-white p-6 shadow-sm">
      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      <label className="block text-xs font-semibold">Full name<input className={input} required maxLength={200} autoComplete="name" value={form.full_name} onChange={(event) => update("full_name", event.target.value)} /></label>
      <label className="block text-xs font-semibold">Email<input className={input} type="email" required autoComplete="email" value={form.email} onChange={(event) => update("email", event.target.value)} /></label>
      <label className="block text-xs font-semibold">Mobile number (optional)<input className={input} type="tel" autoComplete="tel" value={form.mobile} onChange={(event) => update("mobile", event.target.value)} /></label>
      <label className="block text-xs font-semibold">Message (optional)<textarea className={input} rows={4} maxLength={2000} placeholder="Tell us a little about how you would like to help." value={form.message} onChange={(event) => update("message", event.target.value)} /></label>
      <button type="submit" disabled={busy} className="rounded-lg bg-[#142942] px-5 py-3 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Sending…" : "Send enquiry"}</button>
    </form>}
  </main>;
}
