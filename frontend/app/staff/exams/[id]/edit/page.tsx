"use client";

import { useParams } from "next/navigation";
import StaffExamsPage from "../../StaffExamsPage";

export default function EditExaminationPage() {
  const params = useParams<{ id: string }>();
  const examId = Number(params.id);

  if (!Number.isInteger(examId) || examId < 1) {
    return <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">Invalid examination ID.</div>;
  }

  return <StaffExamsPage mode="edit" examId={examId} />;
}
