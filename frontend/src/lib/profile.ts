// Verschlüsseltes Profil: laden, entsperren, anlegen, ändern. Der entschlüsselte Stand und der
// Profilschlüssel liegen nur im Arbeitsspeicher dieser Seite (weg beim Neuladen und beim Abmelden).

import * as React from "react";

import { api, getToken, onTokenChange } from "@/lib/api";
import { forgetKey, rememberKey, rememberedKey } from "@/lib/device-key";
import { isMock } from "@/lib/mock";
import { prfEval, PrfUnsupported } from "@/lib/passkey";
import type { Me } from "@/lib/types";
import {
  decryptProfile,
  ibanValid,
  encryptProfile,
  kekFromPrf,
  newDek,
  newRecoveryCode,
  prfSalt,
  recoveryKeys,
  unwrapDek,
  wrapDek,
  type ProfileData,
} from "@/lib/vault";

export type StoredProfile = {
  ciphertext: string;
  recovery_wrap: string;
  keys: { credential_id: string; wrap: string }[];
  updated_at: string;
};
export type ProfileState = {
  profile: StoredProfile | null;
  credentials: string[];
};

type Unlocked = { userId: number; dek: CryptoKey; data: ProfileData };

let unlocked: Unlocked | null = null;
const listeners = new Set<() => void>();
const set = (u: Unlocked | null) => {
  unlocked = u;
  listeners.forEach((l) => l());
};
let deviceTried = false; // gemerkten Schlüssel einmal pro Anmeldung probieren
if (typeof window !== "undefined")
  onTokenChange(() => {
    set(null); // an- oder abgemeldet: Schlüssel vergessen
    deviceTried = false;
    if (!getToken()) void forgetKey();
  });

/** Auf diesem Gerät gemerkt? Dann ohne Nachfrage entsperren. Passt der Schlüssel nicht mehr
 *  (Profil neu angelegt), wird er verworfen. */
async function unlockFromDevice(): Promise<void> {
  if (!getToken()) return;
  try {
    const me = await api<Me>("/api/me");
    const dek = await rememberedKey(me.id);
    if (!dek || unlocked) return;
    const { profile } = await api<ProfileState>("/api/profile");
    if (!profile) return void forgetKey();
    const data = await decryptProfile(dek, me.id, profile.ciphertext).catch(
      () => null,
    );
    if (!data) return void forgetKey();
    if (!unlocked) set({ userId: me.id, dek, data });
  } catch {
    // offline o. Ä.: dann eben gesperrt
  }
}

/** Entschlüsseltes Profil, solange entsperrt; sonst null */
export function useUnlockedProfile(): ProfileData | null {
  return React.useSyncExternalStore(
    (l) => {
      listeners.add(l);
      if (!deviceTried && !unlocked) {
        deviceTried = true;
        void unlockFromDevice();
      }
      return () => listeners.delete(l);
    },
    () => unlocked?.data ?? null,
    () => null,
  );
}

/** Sperren: auch den auf diesem Gerät gemerkten Schlüssel löschen */
export const lock = () => {
  set(null);
  void forgetKey();
};

async function load(): Promise<ProfileState & { me: Me }> {
  const [state, me] = await Promise.all([
    api<ProfileState>("/api/profile"),
    api<Me>("/api/me"),
  ]);
  return { ...state, me };
}

/** Passkey fragen (nur die übergebenen) und daraus den Schlüssel ableiten */
async function passkeyKek(credentialIds: string[]) {
  if (isMock())
    return {
      credentialId: credentialIds[0],
      kek: await kekFromPrf(new Uint8Array(32)),
    };
  const { credentialId, prf } = await prfEval(credentialIds, await prfSalt());
  return { credentialId, kek: await kekFromPrf(prf) };
}

export async function unlockWithPasskey(): Promise<void> {
  const { profile, me } = await load();
  if (!profile) throw new Error("Noch kein Profil angelegt");
  if (!profile.keys.length)
    throw new Error(
      "Für deine Passkeys ist kein Schlüssel hinterlegt. Bitte den Recovery-Code nehmen.",
    );
  const { credentialId, kek } = await passkeyKek(
    profile.keys.map((k) => k.credential_id),
  );
  const wrap = profile.keys.find((k) => k.credential_id === credentialId)!.wrap;
  const dek = await unwrapDek(kek, wrap);
  set({
    userId: me.id,
    dek,
    data: await decryptProfile(dek, me.id, profile.ciphertext),
  });
}

/** Nach dem Login: PRF-Ausgabe aus derselben Passkey-Abfrage. Still, wenn es nicht passt. */
export async function unlockWithPrf(
  credentialId: string,
  prf: ArrayBuffer,
): Promise<void> {
  try {
    const { profile, me } = await load();
    const wrap = profile?.keys.find(
      (k) => k.credential_id === credentialId,
    )?.wrap;
    if (!profile || !wrap) return;
    const dek = await unwrapDek(await kekFromPrf(prf), wrap);
    set({
      userId: me.id,
      dek,
      data: await decryptProfile(dek, me.id, profile.ciphertext),
    });
  } catch {
    // dann eben gesperrt, wie bisher
  }
}

export async function unlockWithRecovery(
  code: string,
  remember = false,
): Promise<void> {
  const { profile, me } = await load();
  if (!profile) throw new Error("Noch kein Profil angelegt");
  const { kek } = await recoveryKeys(code);
  const dek = await unwrapDek(kek, profile.recovery_wrap).catch(() => {
    throw new Error("Dieser Recovery-Code passt nicht zu deinem Profil.");
  });
  set({
    userId: me.id,
    dek,
    data: await decryptProfile(dek, me.id, profile.ciphertext),
  });
  if (remember) await rememberKey(me.id, dek);
}

/** Offenes Profil auf diesem Gerät merken (Onboarding) */
export async function rememberOnDevice(): Promise<void> {
  const u = needWrappable();
  await rememberKey(u.userId, u.dek);
}

/** Neues Profil (oder alles neu: neuer Schlüssel). Gibt den Recovery-Code zurück, der nur jetzt sichtbar ist.
 *  `withPasskey`: false, wenn der Passkey kein PRF kann; dann entsperrt nur der Recovery-Code. */
export async function createProfile(
  data: ProfileData,
  withPasskey = true,
): Promise<string> {
  const { credentials, me } = await load();
  const dek = await newDek();
  const keys = [];
  if (withPasskey) {
    const { credentialId, kek } = await passkeyKek(credentials);
    keys.push({ credential_id: credentialId, wrap: await wrapDek(dek, kek) });
  }
  const code = newRecoveryCode();
  const rec = await recoveryKeys(code);
  await api("/api/profile", {
    method: "PUT",
    body: JSON.stringify({
      ciphertext: await encryptProfile(dek, me.id, data),
      recovery_wrap: await wrapDek(dek, rec.kek),
      recovery_auth: rec.auth,
      keys,
    }),
  });
  set({ userId: me.id, dek, data });
  return code;
}

/** Onboarding: Profil gleich nach dem Passkey anlegen, noch ohne Daten und nur mit Recovery-Code.
 *  Der Passkey zum Entsperren kommt beim ersten Speichern der Daten dazu (bindPasskey). */
export function startProfile(): Promise<string> {
  return createProfile(EMPTY_PROFILE, false);
}

const REQUIRED: (keyof ProfileData)[] = [
  "first_name",
  "last_name",
  "street",
  "zip",
  "city",
  "email",
  "contract_number",
  "iban",
];

/** Reicht das Profil für einen Antrag? (Onboarding lässt sich überspringen) */
export function profileComplete(d: ProfileData): boolean {
  return REQUIRED.every((k) => d[k].trim() !== "") && ibanValid(d.iban);
}

/** Passkey zum Entsperren hinterlegen, falls noch keiner kann. "no-prf": dieser Passkey kann es nicht
 *  (dann bleibt nur der Recovery-Code); Abbrechen wirft wie jeder Passkey-Dialog. */
export async function bindPasskey(): Promise<"bound" | "already" | "no-prf"> {
  const { profile, credentials } = await load();
  if (profile?.keys.length) return "already";
  try {
    await addPasskeyKey(credentials);
    return "bound";
  } catch (e) {
    if (e instanceof PrfUnsupported) return "no-prf";
    throw e;
  }
}

function need(): Unlocked {
  if (!unlocked) throw new Error("Profil ist gesperrt");
  return unlocked;
}

/** Neuen Code oder Passkey-Schlüssel verpacken braucht den Schlüssel im Klartext; der gemerkte gibt ihn nicht her */
function needWrappable(): Unlocked {
  const u = need();
  if (!u.dek.extractable)
    throw new Error(
      "Dafür bitte einmal sperren und mit dem Recovery-Code oder Passkey entsperren.",
    );
  return u;
}

export async function saveProfile(data: ProfileData): Promise<void> {
  const u = need();
  await api("/api/profile/data", {
    method: "PUT",
    body: JSON.stringify({
      ciphertext: await encryptProfile(u.dek, u.userId, data),
    }),
  });
  set({ ...u, data });
}

/** Neuer Recovery-Code; der alte gilt danach nicht mehr (auch nicht für den Login). */
export async function renewRecoveryCode(): Promise<string> {
  const u = needWrappable();
  const { profile } = await load();
  if (!profile) throw new Error("Noch kein Profil angelegt");
  const code = newRecoveryCode();
  const rec = await recoveryKeys(code);
  await api("/api/profile", {
    method: "PUT",
    body: JSON.stringify({
      ciphertext: profile.ciphertext,
      recovery_wrap: await wrapDek(u.dek, rec.kek),
      recovery_auth: rec.auth,
      keys: profile.keys,
    }),
  });
  return code;
}

/** Passkeys, die das Profil noch nicht entsperren können (z. B. nach Login per Recovery-Code) */
export function passkeysWithoutKey(state: ProfileState): string[] {
  const have = new Set(state.profile?.keys.map((k) => k.credential_id) ?? []);
  return state.credentials.filter((c) => !have.has(c));
}

/** Entsperrt: Profilschlüssel auch für einen weiteren Passkey hinterlegen */
export async function addPasskeyKey(credentialIds: string[]): Promise<void> {
  const u = needWrappable();
  const { credentialId, kek } = await passkeyKek(credentialIds);
  await api(`/api/profile/keys/${credentialId}`, {
    method: "PUT",
    body: JSON.stringify({ wrap: await wrapDek(u.dek, kek) }),
  });
}

export async function resetProfile(): Promise<void> {
  await api("/api/profile", { method: "DELETE" });
  lock();
}

export const EMPTY_PROFILE: ProfileData = {
  first_name: "",
  last_name: "",
  street: "",
  zip: "",
  city: "",
  email: "",
  contract_number: "",
  iban: "",
  account_holder: "",
};
