"use client";

import { FormEvent, useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import {
  fetchStaffEmailSettings,
  saveStaffEmailSettings,
  sendStaffEmailTest,
  StaffEmailSettings,
  testStaffSMTPConnection,
} from "@/src/lib/exams-api";

type EmailForm = {
  host: string; port: number; username: string; password: string; from_email: string;
  from_name: string; use_tls: boolean; use_ssl: boolean;
};
const emptyForm: EmailForm = {
  host: "smtp.gmail.com", port: 587, username: "", password: "", from_email: "",
  from_name: "HBPL", use_tls: true, use_ssl: false,
};
const field = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-slate-800 outline-none focus:border-amber-600 focus:ring-2 focus:ring-amber-600/15";

export default function StaffEmailTestPage() {
  const [email, setEmail] = useState("");
  const [form, setForm] = useState<EmailForm>(emptyForm);
  const [loaded, setLoaded] = useState<StaffEmailSettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [result, setResult] = useState<{ success: boolean; detail: string } | null>(null);

  useEffect(() => {
    fetchStaffEmailSettings(token())
      .then((settings) => {
        setLoaded(settings);
        setForm({
          host: settings.host, port: settings.port, username: settings.username,
          password: "", from_email: settings.from_email, from_name: settings.from_name,
          use_tls: settings.use_tls, use_ssl: settings.use_ssl,
        });
      })
      .catch((error) => setResult({ success: false, detail: error instanceof Error ? error.message : "Could not load SMTP settings." }));
  }, []);

  function set<K extends keyof EmailForm>(key: K, value: EmailForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function saveSettings(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSaving(true); setResult(null);
    try {
      const settings = await saveStaffEmailSettings(token(), {
        ...form,
        password: form.password || undefined,
      });
      setLoaded(settings); setForm((current) => ({ ...current, password: "" }));
      setResult({ success: true, detail: "SMTP settings saved. The password is encrypted and is never displayed here." });
    } catch (error) {
      setResult({ success: false, detail: error instanceof Error ? error.message : "Could not save SMTP settings." });
    } finally { setSaving(false); }
  }

  async function testConnection() {
    setBusy(true); setResult(null);
    try {
      const response = await testStaffSMTPConnection(token());
      setResult({ success: true, detail: response.detail });
    } catch (error) {
      setResult({ success: false, detail: error instanceof Error ? error.message : "SMTP connection failed." });
    } finally { setBusy(false); }
  }

  async function sendTest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setResult(null);
    try { setResult(await sendStaffEmailTest(token(), email.trim())); }
    catch (error) { setResult({ success: false, detail: error instanceof Error ? error.message : "The test email could not be sent." }); }
    finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <p className="mb-1 text-[10px] font-bold uppercase tracking-[.18em] text-amber-700">System tools</p>
        <h1 className="font-heading text-[26px] font-extrabold text-primary">Email delivery settings</h1>
        <p className="mt-1 text-[13px] text-text-muted">Configure SMTP once; exam duty cards and other portal emails will use this sender.</p>
      </header>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 bg-slate-50/80 px-6 py-5">
          <p className="text-[13px] font-bold text-slate-800">SMTP account</p>
          <p className="mt-1 text-[12px] leading-5 text-slate-500">For Gmail, use a Google App Password with 2-Step Verification enabled, not your regular account password. The secret is encrypted in the database and never sent back to the browser.</p>
        </div>
        <form onSubmit={saveSettings} className="grid gap-4 p-6 sm:grid-cols-2">
          <label className="text-xs font-semibold text-slate-700">SMTP host<input required value={form.host} onChange={(e) => set("host", e.target.value)} className={field} placeholder="smtp.gmail.com" /></label>
          <label className="text-xs font-semibold text-slate-700">SMTP port<input required type="number" min={1} max={65535} value={form.port} onChange={(e) => set("port", Number(e.target.value))} className={field} /></label>
          <label className="text-xs font-semibold text-slate-700">SMTP username / email<input required type="email" value={form.username} onChange={(e) => set("username", e.target.value)} className={field} placeholder="you@gmail.com" /></label>
          <label className="text-xs font-semibold text-slate-700">SMTP password / App Password<input required={!loaded?.has_password} type="password" autoComplete="new-password" value={form.password} onChange={(e) => set("password", e.target.value)} className={field} placeholder={loaded?.has_password ? "Saved securely; leave blank to keep it" : "Enter provider App Password"} /></label>
          <label className="text-xs font-semibold text-slate-700">From email<input required type="email" value={form.from_email} onChange={(e) => set("from_email", e.target.value)} className={field} placeholder="you@gmail.com" /></label>
          <label className="text-xs font-semibold text-slate-700">Sender name<input value={form.from_name} onChange={(e) => set("from_name", e.target.value)} className={field} placeholder="HBPL Examination Team" /></label>
          <label className="text-xs font-semibold text-slate-700">Encryption<select value={form.use_ssl ? "ssl" : form.use_tls ? "tls" : "none"} onChange={(e) => { set("use_tls", e.target.value === "tls"); set("use_ssl", e.target.value === "ssl"); }} className={field}><option value="tls">STARTTLS (usually port 587)</option><option value="ssl">SSL (usually port 465)</option><option value="none">None</option></select></label>
          <div className="flex flex-wrap items-end gap-3 sm:col-span-2">
            <button disabled={saving} className="rounded-xl bg-[#0f172a] px-5 py-3 text-xs font-bold text-white disabled:opacity-50">{saving ? "Saving securely…" : "Save SMTP settings"}</button>
            <button type="button" disabled={!loaded?.configured || busy} onClick={() => void testConnection()} className="rounded-xl border border-slate-300 px-5 py-3 text-xs font-bold text-slate-700 disabled:opacity-50">{busy ? "Testing…" : "Test SMTP connection"}</button>
          </div>
        </form>
      </section>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="border-b border-slate-100 bg-slate-50/80 px-6 py-5"><p className="text-[13px] font-bold text-slate-800">Send a test email</p><p className="mt-1 text-[12px] text-slate-500">Save SMTP settings and test the connection before retrying staff ID cards.</p></div>
        <form onSubmit={sendTest} className="flex flex-wrap items-end gap-3 p-6">
          <label className="min-w-64 flex-1 text-xs font-semibold text-slate-700">Send test to<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className={field} /></label>
          <button type="submit" disabled={busy || !email.trim() || !loaded?.configured} className="min-h-11 rounded-xl bg-[#0f172a] px-5 py-3 text-xs font-bold text-white disabled:opacity-50">{busy ? "Sending…" : "Send test email"}</button>
        </form>
      </section>

      {result && <div role={result.success ? "status" : "alert"} aria-live="polite" className={`rounded-xl border px-4 py-3 text-xs leading-5 ${result.success ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-rose-200 bg-rose-50 text-rose-800"}`}><p className="font-bold">{result.success ? "Success" : "Email setup issue"}</p><p className="mt-0.5 break-words">{result.detail}</p></div>}
      <p className="text-[10px] leading-4 text-slate-400">A successful send confirms the mail server accepted the message; it does not guarantee inbox delivery. Check spam and provider sending limits too.</p>
    </div>
  );
}
