import Events, { type HBPLEvent } from "@/src/screens/Events";

const API = process.env.NEXT_PUBLIC_API_URL ?? "https://myhbpl.org";

export default async function EventsPage() {
  try {
    const response = await fetch(`${API}/api/events/`, { cache: "no-store" });
    if (!response.ok) throw new Error("Event API unavailable");
    return <Events events={await response.json() as HBPLEvent[]} />;
  } catch {
    return <Events events={[]} error />;
  }
}
