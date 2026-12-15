import type { ExamPrize } from "@/src/lib/exams-api";

export default function PrizeShowcase({ examName, rankingScope, prizes }: { examName: string; rankingScope?: string; prizes?: ExamPrize[] }) {
  const entries = [...(prizes ?? [])].sort((a, b) => a.sort_order - b.sort_order || (a.rank_start ?? 999999) - (b.rank_start ?? 999999));
  if (!entries.length) return null;
  const singles = entries.filter((item) => item.eligibility_type === "single_rank");
  const ranges = entries.filter((item) => item.eligibility_type === "rank_range");
  const participation = entries.filter((item) => item.eligibility_type === "participant");
  const label = (item: ExamPrize) => item.eligibility_type === "participant" ? "Every participant" : item.eligibility_type === "single_rank" ? `Rank ${item.rank_start}` : `Ranks ${item.rank_start}–${item.rank_end}`;
  return <section aria-label={`Prizes and recognition for ${examName}`} className="mx-auto max-w-7xl px-5 py-10 text-[#172438] sm:px-8 sm:py-14">
    <div className="mb-6 border-b border-[#dfb75f]/50 pb-5"><p className="text-[9px] font-bold uppercase tracking-[.2em] text-[#9b6d20]">Prizes &amp; Recognition</p><h2 className="mt-1 font-heading text-[25px] font-extrabold sm:text-[32px]">Celebrating achievement</h2><p className="mt-2 text-[12px] text-[#687486]">{examName}{rankingScope && <span> · {rankingScope === "overall" ? "Overall rankings" : "Class-wise rankings"}</span>}</p></div>
    {singles.length > 0 && <div className="grid items-stretch gap-4 md:grid-cols-3">{singles.map((item, index) => <PrizeCard key={item.id} item={item} label={label(item)} emphasis={index === 0} />)}</div>}
    {ranges.length > 0 && <div className="mt-4 grid gap-4 md:grid-cols-2">{ranges.map((item) => <PrizeCard key={item.id} item={item} label={label(item)} />)}</div>}
    {participation.map((item) => <article key={item.id} className="mt-4 grid overflow-hidden rounded-2xl border border-[#dfb75f]/45 bg-[#172438] text-white sm:grid-cols-[1fr_240px]">
      <div className="p-6 sm:p-8"><p className="text-[9px] font-bold uppercase tracking-[.18em] text-[#dfb75f]">{label(item)}</p><h3 className="mt-2 font-heading text-[21px] font-extrabold">{item.title}</h3>{item.description && <p className="mt-2 max-w-2xl text-[12px] leading-5 text-white/65">{item.description}</p>}</div>
      {item.image_url ? <div className="relative h-40 overflow-hidden bg-white/5 sm:h-44"><img src={item.image_url} alt={item.image_alt_text || item.title} className="absolute inset-0 h-full w-full object-contain p-4" /></div> : <div aria-hidden="true" className="hidden items-center justify-center text-5xl text-[#dfb75f]/70 sm:flex">✦</div>}
    </article>)}
  </section>;
}

function PrizeCard({ item, label, emphasis = false }: { item: ExamPrize; label: string; emphasis?: boolean }) {
  return <article className={`overflow-hidden rounded-2xl border bg-white ${emphasis ? "border-[#c99b42] shadow-[0_14px_34px_rgba(23,36,56,.12)] md:-translate-y-1" : "border-[#e2e1da]"}`}>
    <div className={`relative h-48 overflow-hidden sm:h-56 ${emphasis ? "bg-[#f8f2e4]" : "bg-[#f7f6f1]"}`}>
      {item.image_url ? <img src={item.image_url} alt={item.image_alt_text || item.title} className="absolute inset-0 h-full w-full object-contain p-5" /> : <div className="absolute inset-0 grid place-content-center px-5 text-center"><span className="text-3xl text-[#b18a43]">✦</span><p className="mt-2 text-[11px] text-[#7c8793]">Prize image coming soon</p></div>}
    </div>
    <div className="p-5"><p className="text-[9px] font-extrabold uppercase tracking-[.16em] text-[#9b6d20]">{label}</p><h3 className="mt-1 font-heading text-[18px] font-extrabold">{item.title}</h3>{item.description && <p className="mt-2 text-[11px] leading-5 text-[#687486]">{item.description}</p>}</div>
  </article>;
}
