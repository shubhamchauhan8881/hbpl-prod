const API = process.env.NEXT_PUBLIC_API_URL ?? "https://myhbpl.org";

export interface VolunteerActivityInput { id?: number; category: string; activity: string; organizer: string; year: number | string; achievement: string; certificate_name?: string }
export interface VolunteerApplication {
  id: number; reference: string; status: "submitted" | "correction_requested" | "approved" | "rejected";
  full_name: string; date_of_birth: string; email: string; mobile: string; locality: string; district: string; state: string;
  preferred_roles: string[]; availability: string; institution: string; qualification: string; academic_year: number;
  declaration: boolean; aadhaar_last_four: string; photo_ready: boolean; signature_ready: boolean;
  education_certificates: Array<{ id: number; name: string }>;
  activities: VolunteerActivityInput[]; review_reason: string; approved_role: string; volunteer_id: string | null;
  card_status: "ready" | "failed" | "pending"; card_error?: string; approval_email_status: string; approval_email_error?: string;
  aadhaar_enabled: boolean; signed_declaration_enabled: boolean;
}

async function request<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    ...init, cache: "no-store",
    headers: { Authorization: `Token ${token}`, ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : Object.entries(body).map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(", ") : value}`).join("; ") || `Request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export const getMyVolunteerApplication = (studentToken: string) => request<{ application: VolunteerApplication | null; account_email: string; aadhaar_enabled: boolean; signed_declaration_enabled: boolean }>(studentToken, "/api/volunteer-application/");
export const submitVolunteerApplication = (studentToken: string, body: FormData) => request<{ application: VolunteerApplication; reference: string }>(studentToken, "/api/volunteer-application/", { method: "POST", body });
export const getStaffVolunteerApplications = (staffToken: string) => request<VolunteerApplication[]>(staffToken, "/api/admin/volunteer-applications/");
export const reviewVolunteerApplication = (staffToken: string, id: number, action: string, data: Record<string, string> = {}) => request<VolunteerApplication>(staffToken, `/api/admin/volunteer-applications/${id}/`, { method: "POST", body: JSON.stringify({ action, ...data }) });

export async function volunteerFile(token: string, path: string): Promise<Blob> {
  const response = await fetch(`${API}${path}`, { headers: { Authorization: `Token ${token}` }, cache: "no-store" });
  if (!response.ok) throw new Error("This private file is not available to your account.");
  return response.blob();
}

export function saveVolunteerFile(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = url; link.download = name; link.click();
  URL.revokeObjectURL(url);
}
