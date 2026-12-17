"use client";

import { useEffect, useState } from "react";
import { token } from "@/src/lib/staff-auth";
import {
  downloadSeatingPDF, ExamCentre, fetchSeatingPlan, fetchStaffExamCentres, fetchStaffExams,
  generateAllSeating, ManagedExam, SeatingPlanData, SeatingRoom, updateSeatingPlan,
} from "@/src/lib/exams-api";

const input = "rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs";
const button = "rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold hover:bg-slate-50 disabled:opacity-50";

function quickRooms(roomCount: number, deskCount: number, capacity: number): SeatingRoom[] {
  return Array.from({ length: roomCount }, (_, room) => ({
    label: `Room ${room + 1}`,
    desks: Array.from({ length: deskCount }, (_, desk) => ({ label: `Desk ${desk + 1}`, capacity })),
  }));
}

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = url; link.download = name; link.click();
  URL.revokeObjectURL(url);
}

export default function SeatingPlanPage() {
  const [exams, setExams] = useState<ManagedExam[]>([]);
  const [centres, setCentres] = useState<ExamCentre[]>([]);
  const [examId, setExamId] = useState(0);
  const [centreId, setCentreId] = useState(0);
  const [plan, setPlan] = useState<SeatingPlanData | null>(null);
  const [rooms, setRooms] = useState<SeatingRoom[]>([]);
  const [roomCount, setRoomCount] = useState(1);
  const [deskCount, setDeskCount] = useState(10);
  const [capacity, setCapacity] = useState(4);
  const [rollStart, setRollStart] = useState("");
  const [rollEnd, setRollEnd] = useState("");
  const [studentId, setStudentId] = useState(0);
  const [target, setTarget] = useState("");
  const [swap, setSwap] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    Promise.all([fetchStaffExams(token()), fetchStaffExamCentres(token())])
      .then(([examList, centreList]) => { setExams(examList); setCentres(centreList); })
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load exams and centres."));
  }, []);
  useEffect(() => {
    if (!examId || !centreId) { setPlan(null); setRooms([]); return; }
    setError("");
    fetchSeatingPlan(token(), examId, centreId)
      .then((data) => { setPlan(data); setRooms(data.rooms); })
      .catch((err) => { setPlan(null); setError(err instanceof Error ? err.message : "Unable to load seating plan."); });
  }, [examId, centreId]);

  const selectedExam = exams.find((exam) => exam.id === examId);
  const availableCentres = centres.filter((centre) => centre.is_active && selectedExam?.centre_ids.includes(centre.id));
  const students = [
    ...Array.from(new Map((plan?.draft_rows ?? []).filter((row) => row.application_id).map((row) => [row.application_id, row])).values()),
    ...(plan?.unassigned_students ?? []),
  ];
  const totalSeats = rooms.reduce((sum, room) => sum + room.desks.reduce((roomSum, desk) => roomSum + desk.capacity, 0), 0);

  async function action(body: Record<string, unknown>, message: string) {
    if (!examId || !centreId) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const data = await updateSeatingPlan(token(), examId, centreId, body);
      setPlan(data); setRooms(data.rooms); setNotice(message);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to update the seating plan."); }
    finally { setBusy(false); }
  }

  async function assignRollRange() {
    const start = Number(rollStart);
    const end = Number(rollEnd);
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start) {
      setError("Enter a valid roll-number range, such as 1 to 300.");
      return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      const data = await updateSeatingPlan(token(), examId, centreId, {
        action: "assign_roll_range_generate", roll_start: start, roll_end: end,
      });
      setPlan(data); setRooms(data.rooms);
      const result = data.range_assignment;
      setNotice(result
        ? `Matched ${result.matched} approved students in rolls ${start}–${end}; moved ${result.moved} to ${data.centre.name} and generated a draft for ${result.centre_student_count} students.${result.unassigned ? ` ${result.unassigned} remain unassigned; increase room capacity.` : ""}`
        : "Generated the centre draft.");
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to assign this roll-number range."); }
    finally { setBusy(false); }
  }

  function editRoom(roomIndex: number, updater: (room: SeatingRoom) => SeatingRoom) {
    setRooms((current) => current.map((room, index) => index === roomIndex ? updater(room) : room));
  }

  async function pdf(kind: "plan" | "attendance", planStatus: "draft" | "published" = "draft") {
    if (!examId || !centreId) return;
    setBusy(true); setError("");
    try { download(await downloadSeatingPDF(token(), examId, centreId, kind, planStatus), `seating-${planStatus}-${kind}-${examId}-${centreId}.pdf`); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to download PDF."); }
    finally { setBusy(false); }
  }

  return <main className="mx-auto max-w-7xl space-y-5 p-6 text-slate-900">
    <header><p className="text-xs font-bold uppercase tracking-widest text-amber-700">Examinations</p><h1 className="mt-1 text-2xl font-bold">Seating Plan</h1><p className="text-sm text-slate-500">Configure desks, seat each centre independently, and publish a validated plan.</p></header>
    {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}
    {notice && <p role="status" className="rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-800">{notice}</p>}
    <section className="flex flex-wrap items-end gap-3 rounded-xl bg-white p-4 shadow-sm">
      <label className="text-xs font-semibold">Exam<br/><select className={`${input} mt-1 min-w-56`} value={examId} onChange={(event) => { setExamId(Number(event.target.value)); setCentreId(0); }}><option value={0}>Select exam</option>{exams.map((exam) => <option key={exam.id} value={exam.id}>{exam.name}</option>)}</select></label>
      <label className="text-xs font-semibold">Centre<br/><select className={`${input} mt-1 min-w-56`} value={centreId} onChange={(event) => setCentreId(Number(event.target.value))}><option value={0}>Select centre</option>{availableCentres.map((centre) => <option key={centre.id} value={centre.id}>{centre.name}</option>)}</select></label>
      <button className={button} disabled={!examId || busy} onClick={async () => { setBusy(true); setError(""); try { const result = await generateAllSeating(token(), examId); setNotice(`Generated ${result.centres.length} configured centre drafts.`); if (centreId) { const data = await fetchSeatingPlan(token(), examId, centreId); setPlan(data); setRooms(data.rooms); } } catch (err) { setError(err instanceof Error ? err.message : "Unable to generate all centres."); } finally { setBusy(false); } }}>Generate all configured centres</button>
    </section>
    {plan && <>
      <section className="grid gap-3 sm:grid-cols-4">{[["Seats", totalSeats], ["Desks", rooms.reduce((sum, room) => sum + room.desks.length, 0)], ["Eligible students", plan.student_count], ["Unassigned", Object.values(plan.unassigned).reduce((sum, count) => sum + count, 0)]].map(([label, value]) => <div key={label} className="rounded-xl bg-white p-4 shadow-sm"><p className="text-xs text-slate-500">{label}</p><p className="text-2xl font-bold">{value}</p></div>)}</section>
      <section className="rounded-xl border border-blue-100 bg-white p-4 shadow-sm">
        <h2 className="font-bold">Bulk assign students by roll-number range</h2>
        <p className="mt-1 text-sm text-slate-500">Approved students in the range will be assigned to <strong>{plan.centre.name}</strong>, then this centre's draft seating plan will be generated automatically. Repeat with another range and centre for other schools. This does not publish the plan.</p>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-xs font-semibold">Roll number from<input className={`${input} mt-1 block w-40`} type="number" min={1} max={1000000} placeholder="1" value={rollStart} onChange={(event) => setRollStart(event.target.value)}/></label>
          <label className="text-xs font-semibold">Roll number to<input className={`${input} mt-1 block w-40`} type="number" min={1} max={1000000} placeholder="300" value={rollEnd} onChange={(event) => setRollEnd(event.target.value)}/></label>
          <button className="rounded-lg bg-blue-900 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800 disabled:opacity-50" disabled={busy || !rollStart || !rollEnd} onClick={() => void assignRollRange()}>{busy ? "Generating..." : `Assign range to ${plan.centre.name} & generate`}</button>
        </div>
        <p className="mt-2 text-xs text-slate-500">Example: choose PPS and enter 1-300, then choose MK Academy and enter 301-500. Students are matched by the number at the end of their roll number.</p>
      </section>
      <section className="rounded-xl bg-white p-4 shadow-sm"><h2 className="font-bold">Class-wise roster</h2><p className="mt-2 text-sm">{Object.entries(plan.class_counts).map(([name, count]) => `${name}: ${count}`).join(" · ") || "No approved students assigned to this centre."}</p>{Object.keys(plan.unassigned).length > 0 && plan.generated_at && <p className="mt-2 text-sm text-amber-700">Unassigned: {Object.entries(plan.unassigned).map(([name, count]) => `${name}: ${count}`).join(" · ")}. {plan.shortfall_reason}</p>}{plan.published_at && <p className="mt-2 text-xs text-green-700">Published plan is active. Draft edits remain private until republished.</p>}</section>
      <section className="rounded-xl bg-white p-4 shadow-sm"><h2 className="font-bold">Rooms and desks</h2><div className="mt-3 flex flex-wrap items-end gap-3"><label className="text-xs">Rooms<input className={`${input} ml-2 w-20`} type="number" min={1} max={200} value={roomCount} onChange={(e) => setRoomCount(Number(e.target.value))}/></label><label className="text-xs">Desks per room<input className={`${input} ml-2 w-20`} type="number" min={1} max={100} value={deskCount} onChange={(e) => setDeskCount(Number(e.target.value))}/></label><label className="text-xs">Seats per desk<input className={`${input} ml-2 w-20`} type="number" min={1} max={12} value={capacity} onChange={(e) => setCapacity(Number(e.target.value))}/></label><button className={button} onClick={() => setRooms(quickRooms(roomCount, deskCount, capacity))}>Quick setup</button><button className={button} disabled={busy || !rooms.length} onClick={() => void action({ action: "setup", rooms }, "Room layout saved. Generate a new draft before publication.")}>Save room layout</button></div>
        <div className="mt-4 grid gap-3 lg:grid-cols-2">{rooms.map((room, ri) => <div key={ri} className="rounded-lg border p-3"><label className="text-xs font-semibold">Room label<input className={`${input} ml-2`} value={room.label} onChange={(e) => editRoom(ri, (old) => ({ ...old, label: e.target.value }))}/></label><label className="ml-3 text-xs">Desks<input className={`${input} ml-2 w-20`} type="number" min={1} max={100} value={room.desks.length} onChange={(e) => { const count = Number(e.target.value); if (count < 1 || count > 100) return; editRoom(ri, (old) => ({ ...old, desks: Array.from({ length: count }, (_, index) => old.desks[index] ?? { label: `Desk ${index + 1}`, capacity }) })); }}/></label><div className="mt-3 grid gap-2 sm:grid-cols-2">{room.desks.map((desk, di) => <div key={di} className="flex gap-2"><input aria-label={`Desk label in ${room.label}`} className={`${input} min-w-0 flex-1`} value={desk.label} onChange={(e) => editRoom(ri, (old) => ({ ...old, desks: old.desks.map((item, index) => index === di ? { ...item, label: e.target.value } : item) }))}/><input aria-label={`Seats at ${desk.label} in ${room.label}`} className={`${input} w-16`} type="number" min={1} max={12} value={desk.capacity} onChange={(e) => editRoom(ri, (old) => ({ ...old, desks: old.desks.map((item, index) => index === di ? { ...item, capacity: Number(e.target.value) } : item) }))}/></div>)}</div></div>)}</div>
      </section>
      <section className="flex flex-wrap gap-2 rounded-xl bg-white p-4 shadow-sm"><button className={button} disabled={busy || !plan.rooms.length} onClick={() => void action({ action: "generate" }, "Draft generated. Review all unassigned students before publication.")}>Generate this centre</button><button className={button} disabled={busy || !plan.generated_at || !plan.draft_current || Object.keys(plan.unassigned).length > 0} onClick={() => void action({ action: "publish" }, "Valid seating plan published.")}>Publish valid draft</button><button className={button} disabled={busy || !plan.generated_at} onClick={() => void pdf("plan")}>Draft room PDF</button><button className={button} disabled={busy || !plan.generated_at} onClick={() => void pdf("attendance")}>Draft attendance</button>{plan.published_at && <><button className={button} disabled={busy} onClick={() => void pdf("plan", "published")}>Published room PDF</button><button className={button} disabled={busy} onClick={() => void pdf("attendance", "published")}>Published attendance</button></>}</section>
      {plan.draft_rows.length > 0 && <><section className="flex flex-wrap items-end gap-2 rounded-xl bg-white p-4 shadow-sm"><h2 className="w-full font-bold">Move or swap in draft</h2><label className="text-xs">Student<br/><select className={input} value={studentId} onChange={(e) => setStudentId(Number(e.target.value))}><option value={0}>Select student</option>{students.map((row) => <option key={row.application_id} value={row.application_id ?? 0}>{row.roll_number} · {row.student_name}</option>)}</select></label><label className="text-xs">Target seat<br/><select className={input} value={target} onChange={(e) => setTarget(e.target.value)}><option value="">Select seat</option>{plan.draft_rows.map((row) => <option key={`${row.room_index}-${row.desk_index}-${row.seat}`} value={`${row.room_index}:${row.desk_index}:${row.seat}`}>{row.room} / {row.desk} / Seat {row.seat}{row.application_id ? " (occupied)" : " (vacant)"}</option>)}</select></label><label className="text-xs"><input type="checkbox" checked={swap} onChange={(e) => setSwap(e.target.checked)}/> Swap if occupied</label><button className={button} disabled={busy || !studentId || !target} onClick={() => { const [room, desk, seat] = target.split(":").map(Number); void action({ action: "move", application_id: studentId, room, desk, seat, swap }, "Draft seating updated."); }}>Apply move</button></section>
      <section className="space-y-4">{plan.rooms.map((room, ri) => <div key={ri} className="overflow-hidden rounded-xl bg-white shadow-sm"><h2 className="border-b bg-slate-50 px-4 py-3 font-bold">{room.label}</h2><div className="overflow-x-auto"><table className="w-full text-left text-xs"><thead><tr>{["Room", "Desk", "Seat", "Roll Number", "Student Name", "Class"].map((label) => <th key={label} className="p-3">{label}</th>)}</tr></thead><tbody>{plan.draft_rows.filter((row) => row.room_index === ri).map((row) => <tr key={`${row.desk_index}-${row.seat}`} className="border-t"><td className="p-3">{row.room}</td><td className="p-3">{row.desk}</td><td className="p-3">{row.seat}</td><td className="p-3">{row.roll_number || <span className="font-semibold text-amber-700">Vacant</span>}</td><td className="p-3">{row.student_name || "—"}</td><td className="p-3">{row.class_name || "—"}</td></tr>)}</tbody></table></div></div>)}</section></>}
    </>}
  </main>;
}
