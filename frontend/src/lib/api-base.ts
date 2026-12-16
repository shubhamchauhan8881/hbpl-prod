/** Keep staff authentication and feature APIs pointed at the same backend. */
const configuredApi = process.env.NEXT_PUBLIC_API_URL?.trim();

export const API_BASE = (configuredApi || (
  process.env.NODE_ENV === "development" ? "http://localhost:8000" : "https://myhbpl.org"
)).replace(/\/$/, "");
