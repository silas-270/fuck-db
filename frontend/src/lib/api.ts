// Zugriff aufs Backend. Login per Passkey; das Sitzungs-Token (Bearer) liegt nur im localStorage des Browsers.

import { isMock, mockApi, mockFileUrl } from "@/lib/mock";
import { createPasskey, getPasskeyWithPrf } from "@/lib/passkey";
import { prfSalt, recoveryKeys } from "@/lib/vault";
import type { Me } from "@/lib/types";

/** PRF-Ausgabe des Passkeys der Anmeldung (für profile.signedIn) */
export type SessionPrf = { credentialId: string; prf: ArrayBuffer };

export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

const KEY = "tracker.session";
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
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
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

/** Rechnung eines Monats hochladen: Datei als Body, gezahlter Preis in Cent (null: bisheriger Preis gilt) */
export function uploadReceipt(
  month: string,
  file: File,
  priceCents: number | null,
) {
  const q = new URLSearchParams({ filename: file.name });
  if (priceCents !== null) q.set("price_cents", String(priceCents));
  return api(`/api/receipts/${month}?${q}`, {
    method: "PUT",
    body: file,
    headers: { "Content-Type": file.type || "application/octet-stream" },
  });
}

/** Datei aus der API als Objekt-URL (der Abruf braucht den Login, ein Link allein reicht nicht) */
export async function fileObjectUrl(path: string): Promise<string> {
  if (isMock()) return mockFileUrl(path);
  const res = await fetch(`${API_URL}${path}`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  });
  if (!res.ok) throw new ApiError(res.status, "Datei nicht abrufbar");
  return URL.createObjectURL(await res.blob());
}

/** Datei in neuem Tab öffnen; der Tab geht sofort auf, sonst blockt der Browser das Popup */
export async function openFile(path: string) {
  const win = window.open("", "_blank");
  try {
    const url = await fileObjectUrl(path);
    if (win) win.location.href = url;
    else window.location.href = url;
  } catch (e) {
    win?.close();
    throw e;
  }
}

type Ceremony = { challenge_id: string; options: Record<string, unknown> };
type SignedIn = { token: string; user: Me };

/** Anmelden. Gibt die PRF-Ausgabe des Passkeys zurück (falls er das kann): damit entsperrt
 *  profile.signedIn das Profil ohne zweite Abfrage. */
export async function signIn(): Promise<SessionPrf | null> {
  if (isMock()) {
    setToken("mock");
    return null;
  }
  const c = await api<Ceremony>(
    "/api/auth/login/options",
    { method: "POST" },
    null,
  );
  const { credential, credentialId, prf } = await getPasskeyWithPrf(
    c.options,
    await prfSalt(),
  );
  const r = await api<SignedIn>(
    "/api/auth/login/verify",
    {
      method: "POST",
      body: JSON.stringify({ challenge_id: c.challenge_id, credential }),
    },
    null,
  );
  setToken(r.token);
  return prf ? { credentialId, prf } : null;
}

/** Einladung einlösen: Passkey erstellen, danach ist man angemeldet */
export async function register(
  invite: string,
  name: string,
): Promise<SessionPrf | null> {
  if (isMock()) {
    setToken("mock");
    return null;
  }
  const c = await api<Ceremony>(
    "/api/auth/register/options",
    { method: "POST", body: JSON.stringify({ token: invite, name }) },
    null,
  );
  const { credential, credentialId, prf } = await createPasskey(
    c.options,
    await prfSalt(),
  );
  const r = await api<SignedIn>(
    "/api/auth/register/verify",
    {
      method: "POST",
      body: JSON.stringify({ challenge_id: c.challenge_id, credential }),
    },
    null,
  );
  setToken(r.token);
  return prf ? { credentialId, prf } : null;
}

/** Passkey weg: mit dem Recovery-Code einen neuen Passkey fürs bestehende Konto anlegen und anmelden */
export async function recover(code: string): Promise<SessionPrf | null> {
  const { auth } = await recoveryKeys(code); // wirft bei falsch abgetipptem Code
  if (isMock()) {
    setToken("mock");
    return null;
  }
  const c = await api<Ceremony>(
    "/api/auth/recover/options",
    { method: "POST", body: JSON.stringify({ recovery_auth: auth }) },
    null,
  );
  const { credential, credentialId, prf } = await createPasskey(
    c.options,
    await prfSalt(),
  );
  const r = await api<SignedIn>(
    "/api/auth/recover/verify",
    {
      method: "POST",
      body: JSON.stringify({ challenge_id: c.challenge_id, credential }),
    },
    null,
  );
  setToken(r.token);
  return prf ? { credentialId, prf } : null;
}

export async function signOut(): Promise<void> {
  try {
    await api("/api/auth/logout", { method: "POST" });
  } catch {} // abgemeldet wird lokal ohnehin
  setToken(null);
}
