// Zugriff aufs Backend. Login = HTTP Basic, die Zugangsdaten liegen nur im localStorage des Browsers.

import { isMock, mockApi, mockReceiptUrl } from "@/lib/mock";

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

const KEY = "tracker.auth";
const listeners = new Set<() => void>();

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(KEY);
}

export function setToken(token: string | null) {
  if (token) window.localStorage.setItem(KEY, token);
  else window.localStorage.removeItem(KEY);
  listeners.forEach((l) => l());
}

export function onTokenChange(l: () => void): () => void {
  listeners.add(l);
  return () => listeners.delete(l);
}

export function basicToken(user: string, password: string): string {
  const bytes = new TextEncoder().encode(`${user}:${password}`); // auch Umlaute im Passwort
  return btoa(String.fromCharCode(...bytes));
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(
  path: string,
  init: RequestInit = {},
  token = getToken(),
): Promise<T> {
  if (isMock()) {
    try {
      return await mockApi<T>(path, init, token);
    } catch (e) {
      if (
        e instanceof ApiError &&
        e.status === 401 &&
        token &&
        token === getToken()
      )
        setToken(null);
      throw e;
    }
  }
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      ...init,
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Basic ${token}` } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError(0, `Backend nicht erreichbar (${API_URL})`);
  }
  if (res.status === 401 && token === getToken()) setToken(null); // abgelaufen/falsch: zurück zum Login
  if (!res.ok) {
    let msg = res.statusText || `Fehler ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") msg = body.detail;
      else if (Array.isArray(body.detail))
        msg = body.detail.map((d: { msg: string }) => d.msg).join(", ");
    } catch {}
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const fetcher = <T>(path: string) => api<T>(path);

/** Rechnung eines Monats hochladen: Datei als Body, gezahlter Preis in Cent */
export function uploadReceipt(month: string, file: File, priceCents: number) {
  const q = new URLSearchParams({
    price_cents: String(priceCents),
    filename: file.name,
  });
  return api(`/api/receipts/${month}?${q}`, {
    method: "PUT",
    body: file,
    headers: { "Content-Type": file.type || "application/octet-stream" },
  });
}

/** Rechnung als Objekt-URL zum Ansehen (der Abruf braucht den Login, ein Link allein reicht nicht) */
export async function receiptObjectUrl(month: string): Promise<string> {
  if (isMock()) return mockReceiptUrl(month);
  const res = await fetch(`${API_URL}/api/receipts/${month}/file`, {
    headers: { Authorization: `Basic ${getToken()}` },
  });
  if (!res.ok) throw new ApiError(res.status, "Rechnung nicht abrufbar");
  return URL.createObjectURL(await res.blob());
}
