export function token(): string {
  if (typeof window === "undefined") return "";
  return localStorage.getItem(storageKey()) ?? "";
}

export function saveToken(value: string): void {
  if (typeof window !== "undefined") localStorage.setItem(storageKey(), value);
}

export function clearToken(): void {
  if (typeof window !== "undefined") localStorage.removeItem(storageKey());
}

function storageKey(): string {
  // Local and live sites must not reuse each other's backend authentication token.
  return `admin_token:${window.location.hostname}`;
}
