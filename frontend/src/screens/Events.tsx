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
const categoryClass = (category: string) => category === "cricket" ? "bg-primary text-white" :
  category === "community" || category === "volunteer" ? "bg-accent-peach text-accent-dark" : "bg-primary-light text-primary";

function EventCard({ event, past }: { event: HBPLEvent; past: boolean }) {
  const date = dateParts(event.date);
  return <article className="bg-white rounded-3xl shadow-[0px_1px_3px_rgba(0,0,0,0.07),0px_4px_16px_rgba(0,0,0,0.05)] flex flex-col md:flex-row gap-0 overflow-hidden">
    <div className="shrink-0 bg-primary-light flex flex-col items-center justify-center px-8 py-6 min-w-30">
      <span className="text-[11px] font-semibold text-primary tracking-widest uppercase">{date.month}</span>
      <span className="font-heading font-extrabold text-[40px] leading-none text-primary">{date.day}</span>
      <span className="text-[12px] text-text-muted font-medium">{date.year}</span>
    </div>
    <div className="flex flex-col md:flex-row gap-6 items-start md:items-center flex-1 p-8">
      {event.poster_url && <img src={event.poster_url} alt={`${event.title} poster`} className="h-36 w-full rounded-xl bg-page object-contain md:h-28 md:w-24" />}
      <div className="flex flex-col gap-2.5 flex-1 min-w-0">
        <div className="flex items-center gap-3 flex-wrap">
          <span className={`px-3 py-1 rounded-full text-[11px] font-semibold tracking-wide uppercase ${categoryClass(event.category)}`}>{event.category}</span>
          {event.location && <span className="flex items-center gap-1.5 text-text-muted text-[13px]"><svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z" /><path strokeLinecap="round" strokeLinejoin="round" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z" /></svg>{event.location}</span>}
        </div>
        <h3 className="font-heading font-extrabold text-[20px] text-primary break-words">{event.title}</h3>
        <p className="text-text-muted text-[12px]">{timeLabel(event.date)} IST{event.end_date ? ` – ${timeLabel(event.end_date)} IST` : ""}</p>
        {event.description && <p className="text-text-body text-[14px] leading-[1.6] whitespace-pre-line break-words">{event.description}</p>}
      </div>
      {!past && event.action_available && event.action_url && <Link href={event.action_url} className="shrink-0 bg-primary text-white font-semibold text-[13px] px-6 py-3 rounded-xl hover:bg-primary-dark transition-colors">{event.action_label}</Link>}
    </div>
  </article>;
}

export default function Events({ events, error = false }: { events: HBPLEvent[]; error?: boolean }) {
  const upcoming = events.filter(event => !event.is_past).sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  const past = events.filter(event => event.is_past).sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime());
  return <div className="bg-page min-h-screen">
    <section className="max-w-7xl mx-auto px-6 md:px-8 pt-16 pb-12"><div className="flex flex-col gap-4 max-w-2xl"><span className="text-[11px] font-semibold text-text-muted tracking-[0.12em] uppercase inline-flex items-center gap-2"><span className="w-4 h-px bg-text-muted inline-block" />Calendar</span><h1 className="font-heading font-extrabold text-[42px] md:text-[48px] leading-[1.05] text-primary tracking-tight">Upcoming Events</h1><div className="w-12 h-1 rounded-full bg-accent" /><p className="text-text-body text-[15px] leading-[1.7] mt-2">Stay up to date with HBPL exams, cricket tournaments, workshops, and community programmes.</p></div></section>
    <main className="max-w-7xl mx-auto px-6 md:px-8 pb-20 space-y-14">
      {error ? <p role="alert" className="rounded-xl bg-white p-8 text-text-body">Events could not be loaded. Please try again later.</p> : <>
        <section aria-label="Upcoming events" className="flex flex-col gap-5">{upcoming.length ? upcoming.map(event => <EventCard key={event.id} event={event} past={false} />) : <p className="rounded-xl bg-white p-8 text-text-body">No upcoming events have been published yet.</p>}</section>
        {past.length > 0 && <section aria-label="Past events"><h2 className="font-heading text-2xl font-extrabold text-primary mb-5">Past Events</h2><div className="flex flex-col gap-5">{past.map(event => <EventCard key={event.id} event={event} past />)}</div></section>}
      </>}
    </main>
  </div>;
}
