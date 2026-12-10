import Link from "next/link";

const API = process.env.NEXT_PUBLIC_API_URL ?? "https://myhbpl.org";

interface Sponsor {
  id: number;
  business_name: string;
  logo_url: string | null;
  description: string;
  founder_name: string;
  founder_designation: string;
  founder_photo_url: string | null;
  event_title: string | null;
  season: string;
  website_url: string;
}

export default async function SponsorsPage() {
  let sponsors: Sponsor[] = [];
  let unavailable = false;
  try {
    const response = await fetch(`${API}/api/sponsors/`, { cache: "no-store" });
    if (!response.ok) throw new Error("Sponsor list unavailable");
    sponsors = await response.json();
  } catch {
    unavailable = true;
  }

  return (
    <div className="min-h-screen bg-[#f5f7fa]">
      <section className="bg-[#11243a] px-6 py-16 text-white sm:py-20">
        <div className="mx-auto max-w-6xl">
          <p className="mb-4 text-xs font-bold uppercase tracking-[0.28em] text-[#d8ab55]">HBPL Community</p>
          <h1 className="font-heading text-4xl font-extrabold tracking-tight sm:text-5xl">Our Sponsors</h1>
          <p className="mt-5 max-w-2xl text-base leading-7 text-slate-300">Meet the businesses and people helping HBPL bring opportunities to our community.</p>
        </div>
      </section>

      <main className="mx-auto max-w-6xl px-6 py-12 sm:py-16">
        {unavailable ? <div role="alert" className="rounded-2xl border border-amber-200 bg-white p-8 text-slate-700">Sponsors could not be loaded. Please try again later.</div> :
          sponsors.length === 0 ? <div className="rounded-2xl border border-slate-200 bg-white p-12 text-center"><h2 className="font-heading text-xl font-bold text-[#11243a]">Sponsors will appear here soon</h2><p className="mt-2 text-slate-600">Check back for our latest community partners.</p></div> :
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            {sponsors.map((sponsor) => <article key={sponsor.id} className="flex min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
              <div className="flex h-48 items-center justify-center border-b border-slate-100 bg-[#f8fafc] p-8">
                {sponsor.logo_url && <img src={sponsor.logo_url} alt={`${sponsor.business_name} logo`} className="h-full w-full object-contain" />}
              </div>
              <div className="flex flex-1 flex-col p-6">
                <h2 className="font-heading text-xl font-extrabold leading-snug text-[#11243a] break-words">{sponsor.business_name}</h2>
                <p className="mt-3 flex-1 whitespace-pre-line text-sm leading-6 text-slate-600 break-words">{sponsor.description}</p>
                {(sponsor.event_title || sponsor.season) && <p className="mt-5 border-l-2 border-[#c99a38] pl-3 text-xs font-semibold uppercase tracking-wide text-[#745219]">Supporting {sponsor.event_title || sponsor.season}{sponsor.event_title && sponsor.season ? ` · ${sponsor.season}` : ""}</p>}
                <div className="mt-6 flex items-center gap-3 border-t border-slate-100 pt-5">
                  {sponsor.founder_photo_url && <img src={sponsor.founder_photo_url} alt={sponsor.founder_name} className="h-14 w-14 shrink-0 rounded-full border border-slate-200 object-cover" />}
                  <div className="min-w-0"><p className="font-semibold leading-5 text-[#11243a] break-words">{sponsor.founder_name}</p>{sponsor.founder_designation && <p className="mt-0.5 text-sm text-slate-500 break-words">{sponsor.founder_designation}</p>}</div>
                </div>
                {sponsor.website_url && <Link href={sponsor.website_url} target="_blank" rel="noopener noreferrer" className="mt-5 inline-flex w-fit items-center gap-2 text-sm font-bold text-[#805a19] underline decoration-[#c99a38] underline-offset-4 hover:text-[#11243a]">Visit Website <span aria-hidden>↗</span></Link>}
              </div>
            </article>)}
          </div>}
      </main>
    </div>
  );
}
