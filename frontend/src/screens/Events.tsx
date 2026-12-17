import Link from "next/link";

export type HBPLEvent = {
  id: number; title: string; category: string; date: string; end_date: string | null;
  location: string; description: string; poster_url: string | null;
  action_label: string; action_url: string; action_available: boolean; is_past: boolean;
};

const zone = "Asia/Kolkata";
const dateParts = (value: string) => ({
  month: new Intl.DateTimeFormat("en-IN", { month: "short", timeZone: zone }).format(new Date(value)),
  day: new Intl.DateTimeFormat("en-IN", { day: "2-digit", timeZone: zone }).format(new Date(value)),
  year: new Intl.DateTimeFormat("en-IN", { year: "numeric", timeZone: zone }).format(new Date(value)),
});
const timeLabel = (value: string) => new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: zone }).format(new Date(value));
const categoryClass = (category: string) => category === "cricket" ? "bg-[#d8a841] text-[#172438]" :
  category === "community" || category === "volunteer" ? "bg-[#e9edf5] text-[#173b7a]" : "bg-[#dce8ff] text-[#06458a]";

function eventCopy(description: string) {
  const lines = description.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const isDateHeading = (line: string) => /^important dates\s*:?[\s]*$/i.test(line);
  const isBullet = (line: string) => /^[-•]\s*/.test(line);
  const highlights = lines.filter(isBullet).map((line) => line.replace(/^[-•]\s*/, ""));
  const summary = lines.filter((line) => !isDateHeading(line) && !isBullet(line));
  return { highlights, summary };
}

function CalendarIcon() {
  return <svg aria-hidden="true" className="h-4 w-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 10h17"/></svg>;
}

function PinIcon() {
  return <svg aria-hidden="true" className="h-4 w-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/></svg>;
}

function EventCard({ event, past }: { event: HBPLEvent; past: boolean }) {
  const date = dateParts(event.date);
  const { highlights, summary } = eventCopy(event.description);
  const registerHref = event.action_url || "/exams";
  return <article className="overflow-hidden rounded-[28px] border border-[#e2e6ed] bg-white shadow-[0_18px_55px_rgba(18,38,66,.08)] transition-shadow hover:shadow-[0_24px_64px_rgba(18,38,66,.13)]">
    <div className="grid lg:grid-cols-[minmax(300px,.82fr)_minmax(0,1.18fr)]">
      <div className="relative flex min-h-[300px] items-center justify-center overflow-hidden bg-[#132944] p-7 md:min-h-[390px] md:p-9">
        <div aria-hidden="true" className="absolute -right-16 -top-20 h-72 w-72 rounded-full border border-white/10" />
        <div aria-hidden="true" className="absolute -bottom-32 -left-24 h-80 w-80 rounded-full border border-[#d8a841]/25" />
        {event.poster_url ? <img src={event.poster_url} alt={`${event.title} event banner`} className="relative z-10 max-h-[350px] w-full max-w-[440px] rounded-2xl object-contain shadow-[0_22px_50px_rgba(0,0,0,.28)] md:max-h-[430px]" /> : <div className="relative z-10 flex min-h-[250px] w-full max-w-[440px] flex-col justify-between rounded-2xl border border-white/15 bg-white/[.06] p-7 text-white md:min-h-[330px] md:p-9">
          <span className="text-xs font-bold uppercase tracking-[.2em] text-[#e1b957]">HBPL · {event.category}</span>
          <div><p className="mb-2 text-sm font-semibold uppercase tracking-[.16em] text-white/65">Upcoming event</p><p className="font-heading text-3xl font-extrabold leading-tight md:text-4xl">{event.title}</p></div>
          <div className="flex items-end justify-between border-t border-white/15 pt-4"><span className="text-sm text-white/70">{date.month} {date.year}</span><span className="font-heading text-6xl font-extrabold leading-none text-[#e1b957]">{date.day}</span></div>
        </div>}
        {event.poster_url && <div className="absolute bottom-5 left-5 z-20 rounded-xl border border-white/15 bg-[#10243d]/90 px-4 py-2 text-white shadow-lg backdrop-blur-sm md:bottom-7 md:left-7"><span className="block text-[10px] font-bold uppercase tracking-[.2em] text-[#e1b957]">{date.month} · {date.year}</span><span className="font-heading text-3xl font-extrabold leading-none">{date.day}</span></div>}
      </div>

      <div className="flex min-w-0 flex-col p-6 md:p-9 lg:p-10">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`rounded-full px-3 py-1.5 text-[10px] font-bold uppercase tracking-[.14em] ${categoryClass(event.category)}`}>{event.category}</span>
          {!past && event.action_available && <span className="rounded-full bg-[#e8f7ef] px-3 py-1.5 text-[10px] font-bold uppercase tracking-[.1em] text-[#17744a]">Registration open</span>}
          {event.location && <span className="inline-flex min-w-0 items-center gap-1.5 text-xs text-[#68788d]"><PinIcon />{event.location}</span>}
        </div>
        <h3 className="mt-5 font-heading text-[25px] font-extrabold leading-tight text-[#123f78] md:text-[32px]">{event.title}</h3>
        <div className="mt-4 flex items-start gap-2.5 rounded-xl bg-[#f3f6fb] px-4 py-3 text-sm font-semibold text-[#315675]"><CalendarIcon /><span>{timeLabel(event.date)} IST{event.end_date ? ` – ${timeLabel(event.end_date)} IST` : ""}</span></div>

        {summary.length > 0 && <div className="mt-5 space-y-2.5 text-[14px] leading-[1.7] text-[#495a70]">{summary.map((line, index) => <p key={`${event.id}-summary-${index}`}>{line}</p>)}</div>}

        {highlights.length > 0 && <section className="mt-6 rounded-2xl border border-[#e4e9f1] bg-[#fbfcfe] p-4 md:p-5" aria-label="Event highlights">
          <h4 className="text-[11px] font-extrabold uppercase tracking-[.16em] text-[#a36d17]">Important dates & highlights</h4>
          <ul className="mt-3 grid gap-2.5 sm:grid-cols-2">{highlights.map((point, index) => <li key={`${event.id}-highlight-${index}`} className="flex gap-2.5 text-[13px] leading-5 text-[#263d58]"><span aria-hidden="true" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#d69b2c]" /><span>{point}</span></li>)}</ul>
        </section>}

        <div className="mt-auto flex flex-wrap items-center justify-between gap-4 pt-7">
          <div><p className="text-[10px] font-bold uppercase tracking-[.16em] text-[#8490a0]">Organised by HBPL</p><p className="mt-1 text-xs text-[#68788d]">Plan ahead and join the event.</p></div>
          {!past && event.action_available && <Link href={registerHref} className="inline-flex min-h-12 items-center justify-center gap-3 rounded-xl bg-[#06458a] px-7 py-3 text-sm font-bold text-white shadow-[0_8px_20px_rgba(6,69,138,.18)] transition hover:-translate-y-0.5 hover:bg-[#123f78] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#d69b2c]">{event.action_label || "Register now"}<span aria-hidden="true">→</span></Link>}
          {!past && !event.action_available && <span className="rounded-xl bg-[#f3f4f6] px-5 py-3 text-xs font-semibold text-[#6c7786]">Registration not open</span>}
        </div>
      </div>
    </div>
  </article>;
}

export default function Events({ events, error = false }: { events: HBPLEvent[]; error?: boolean }) {
  const upcoming = events.filter(event => !event.is_past).sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  const past = events.filter(event => event.is_past).sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime());
  return <div className="min-h-screen bg-[#f7f7f4]">
    <section className="mx-auto max-w-7xl px-6 pb-10 pt-14 md:px-8 md:pt-16"><div className="max-w-3xl"><span className="inline-flex items-center gap-2 text-[11px] font-bold uppercase tracking-[.18em] text-[#a36d17]"><span className="h-px w-6 bg-[#d69b2c]" />HBPL calendar</span><h1 className="mt-4 font-heading text-[42px] font-extrabold leading-[1.03] tracking-tight text-[#06458a] md:text-[58px]">Upcoming Events</h1><div className="mt-5 h-1 w-16 rounded-full bg-[#e28a00]" /><p className="mt-5 max-w-2xl text-[15px] leading-7 text-[#4c5e73] md:text-base">Stay up to date with HBPL exams, cricket tournaments, workshops, and community programmes.</p></div></section>
    <main className="mx-auto max-w-7xl space-y-12 px-6 pb-20 md:px-8">
      {error ? <p role="alert" className="rounded-2xl border border-[#e2e6ed] bg-white p-8 text-[#4c5e73]">Events could not be loaded. Please try again later.</p> : <>
        <section aria-label="Upcoming events" className="flex flex-col gap-7">{upcoming.length ? upcoming.map(event => <EventCard key={event.id} event={event} past={false} />) : <p className="rounded-2xl border border-[#e2e6ed] bg-white p-8 text-[#4c5e73]">No upcoming events have been published yet.</p>}</section>
        {past.length > 0 && <section aria-label="Past events"><h2 className="mb-5 font-heading text-2xl font-extrabold text-[#06458a]">Past Events</h2><div className="flex flex-col gap-7">{past.map(event => <EventCard key={event.id} event={event} past />)}</div></section>}
      </>}
    </main>
  </div>;
}
