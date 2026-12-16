export function token(): string {
  return typeof window !== "undefined" ? localStorage.getItem("admin_token") ?? "" : "";
}
