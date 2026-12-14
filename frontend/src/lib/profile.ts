// Verschlüsseltes Profil: laden, entsperren, anlegen, ändern.
//
// So soll es sich anfühlen: Das Profil ist einfach offen. Dafür entsperrt diese Datei selbst, in dieser
// Reihenfolge, und fragt nur, wenn beides nicht geht:
//   1. Schlüssel, der auf diesem Gerät liegt (device-key.ts; weg beim Abmelden)
//   2. PRF-Ausgabe des Passkeys aus der Anmeldung (Login, Einladung, Wiederherstellung), falls für ihn
//      ein Schlüssel hinterlegt ist
// Erst dann zeigt die Seite „Mit Passkey entsperren“ bzw. das Feld für den Recovery-Code.
//
// Jedes Entsperren endet in opened(): Profil anzeigen, Schlüssel auf diesem Gerät merken und den Passkey
// der Anmeldung als Schlüssel hinterlegen, falls er PRF kann und noch keinen hat. Der Nutzer muss nie
// etwas „einrichten“.

import * as React from "react";

import { api, getToken, onTokenChange, type SessionPrf } from "@/lib/api";
import { forgetKey, rememberKey, rememberedKey } from "@/lib/device-key";
import { isMock } from "@/lib/mock";
import { prfEval } from "@/lib/passkey";
import type { Me } from "@/lib/types";
import {
  decryptProfile,
  encryptProfile,
  ibanValid,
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
let checking = false; // automatisches Entsperren läuft: noch nicht „gesperrt“ anzeigen
let autoTried = false;
let sessionPrf: SessionPrf | null = null;

const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const set = (u: Unlocked | null) => {
  unlocked = u;
  emit();
};

if (typeof window !== "undefined")
  onTokenChange(() => {
    set(null);
    autoTried = false;
    if (!getToken()) {
      sessionPrf = null;
      void forgetKey(); // abgemeldet: nichts bleibt auf dem Gerät
    }
  });

function subscribe(l: () => void) {
  listeners.add(l);
  if (!autoTried && !unlocked) {
    autoTried = true;
    void autoUnlock();
  }
  return () => listeners.delete(l);
}

/** Entschlüsseltes Profil, solange entsperrt; sonst null */
export function useUnlockedProfile(): ProfileData | null {
  return React.useSyncExternalStore(
    subscribe,
    () => unlocked?.data ?? null,
    () => null,
  );
}

/** true, solange die Seite noch selbst zu entsperren versucht (dann keine Entsperr-Knöpfe zeigen) */
export function useUnlocking(): boolean {
  return React.useSyncExternalStore(
    subscribe,
    () => checking || (!autoTried && !unlocked && !!getToken()),
    () => true,
  );
}

/** Nach Login, Einladung oder Wiederherstellung: PRF-Ausgabe des Passkeys (falls er das kann) */
export function signedIn(prf: SessionPrf | null): void {
  log("angemeldet", { loginPrf: !!prf, id: prf?.credentialId ?? null });
  sessionPrf = prf;
  void autoUnlock();
}

async function load(): Promise<ProfileState & { me: Me }> {
  const [state, me] = await Promise.all([
    api<ProfileState>("/api/profile"),
    api<Me>("/api/me"),
  ]);
  return { ...state, me };
}

// Diagnose (vorübergehend): was beim automatischen Entsperren passiert, nur in der Browser-Konsole
const log = (...a: unknown[]) => console.info("[profil]", ...a);

async function autoUnlock(): Promise<void> {
  log("autoUnlock: start", {
    token: !!getToken(),
    offen: !!unlocked,
    loginPrf: sessionPrf?.credentialId ?? null,
  });
  if (!getToken() || unlocked) return;
  checking = true;
  emit();
  try {
    const { profile, me } = await load();
    log("geladen", {
      profil: !!profile,
      offen: !!unlocked,
      schluessel: profile?.keys.map((k) => k.credential_id),
    });
    if (!profile || unlocked) return;
    // 1. auf diesem Gerät gemerkt
    let saved = await rememberedKey(me.id);
    log("Gerät", { gemerkt: !!saved, exportierbar: saved?.extractable });
    if (saved && !saved.extractable) {
      await forgetKey(); // von einer älteren Version, taugt nicht für neuen Code/Passkey
      saved = null;
    }
    if (saved) {
      const data = await decryptProfile(saved, me.id, profile.ciphertext).catch(
        () => null,
      );
      if (data) return await opened(me.id, saved, data, profile);
      await forgetKey(); // passt nicht mehr (Profil neu angelegt)
    }
    // 2. Passkey aus der Anmeldung
    const s = sessionPrf;
    const wrap =
      s && profile.keys.find((k) => k.credential_id === s.credentialId)?.wrap;
    log("Login-Passkey", {
      id: s?.credentialId ?? null,
      prfTyp: s ? Object.prototype.toString.call(s.prf) : null,
      prfLaenge: s?.prf.byteLength,
      passtZuSchluessel: !!wrap,
    });
    if (s && wrap) {
      const dek = await unwrapDek(await kekFromPrf(s.prf), wrap);
      await opened(
        me.id,
        dek,
        await decryptProfile(dek, me.id, profile.ciphertext),
        profile,
      );
    }
    log("autoUnlock: ende", { offen: !!unlocked });
  } catch (e) {
    log("autoUnlock: Fehler", e); // dann fragt die Seite
  } finally {
    checking = false;
    emit();
  }
}

/** Jedes Entsperren endet hier */
async function opened(
  userId: number,
  dek: CryptoKey,
  data: ProfileData,
  profile: StoredProfile,
) {
  set({ userId, dek, data });
  await rememberKey(userId, dek).then(
    () => log("auf Gerät gemerkt"),
    (e) => log("merken fehlgeschlagen", e),
  );
  const s = sessionPrf;
  if (s && !profile.keys.some((k) => k.credential_id === s.credentialId)) {
    await api(`/api/profile/keys/${s.credentialId}`, {
      method: "PUT",
      body: JSON.stringify({
        wrap: await wrapDek(dek, await kekFromPrf(s.prf)),
      }),
    }).catch(() => {}); // nicht schlimm: dann beim nächsten Mal
  }
}

/** Knopf „Mit Passkey entsperren“: nur die Passkeys, für die ein Schlüssel hinterlegt ist */
export async function unlockWithPasskey(): Promise<void> {
  const { profile, me } = await load();
  if (!profile?.keys.length) throw new Error("Bitte den Recovery-Code nehmen.");
  const { credentialId, prf } = isMock()
    ? {
        credentialId: profile.keys[0].credential_id,
        prf: new Uint8Array(32).buffer,
      }
    : await prfEval(
        profile.keys.map((k) => k.credential_id),
        await prfSalt(),
      );
  const wrap = profile.keys.find((k) => k.credential_id === credentialId)!.wrap;
  const dek = await unwrapDek(await kekFromPrf(prf), wrap);
  await opened(
    me.id,
    dek,
    await decryptProfile(dek, me.id, profile.ciphertext),
    profile,
  );
}

export async function unlockWithRecovery(code: string): Promise<void> {
  const { profile, me } = await load();
  if (!profile) throw new Error("Noch kein Profil angelegt");
  const { kek } = await recoveryKeys(code);
  const dek = await unwrapDek(kek, profile.recovery_wrap).catch(() => {
    throw new Error("Dieser Recovery-Code passt nicht zu deinem Profil.");
  });
  await opened(
    me.id,
    dek,
    await decryptProfile(dek, me.id, profile.ciphertext),
    profile,
  );
}

/** Neues Profil (Onboarding oder nach „Profil neu eingeben“), noch ohne Daten. Gibt den Recovery-Code
 *  zurück, der nur jetzt sichtbar ist. */
export async function startProfile(): Promise<string> {
  const { me } = await load();
  const dek = await newDek();
  const code = newRecoveryCode();
  const rec = await recoveryKeys(code);
  const ciphertext = await encryptProfile(dek, me.id, EMPTY_PROFILE);
  await api("/api/profile", {
    method: "PUT",
    body: JSON.stringify({
      ciphertext,
      recovery_wrap: await wrapDek(dek, rec.kek),
      recovery_auth: rec.auth,
      keys: [], // den Passkey hängt opened() an, wenn er PRF kann
    }),
  });
  await opened(me.id, dek, EMPTY_PROFILE, {
    ciphertext,
    recovery_wrap: "",
    keys: [],
    updated_at: "",
  });
  return code;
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

function need(): Unlocked {
  if (!unlocked) throw new Error("Profil ist gesperrt");
  return unlocked;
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
  const u = need();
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

export async function resetProfile(): Promise<void> {
  await api("/api/profile", { method: "DELETE" });
  set(null);
  await forgetKey();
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
