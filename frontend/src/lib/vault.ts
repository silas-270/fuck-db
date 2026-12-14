// Verschlüsselung des Profils im Browser (ACCOUNTS.md, Schritt 3). Nur WebCrypto, keine Abhängigkeiten.
//
// Profilschlüssel (DEK): zufällig, AES-GCM-256. Er verschlüsselt das Profil und liegt nur verpackt beim
// Server: einmal je Passkey (Schlüssel aus PRF) und einmal mit dem Recovery-Code. Format aller
// verschlüsselten Werte: "v1.<iv>.<chiffretext+tag>" (Base64url). Den Klartext sieht der Server nie.

export type ProfileData = {
  first_name: string;
  last_name: string;
  street: string;
  zip: string;
  city: string;
  email: string;
  contract_number: string;
  iban: string;
  account_holder: string; // optional, sonst Vor- und Nachname
};

const enc = new TextEncoder();
const dec = new TextDecoder();

export function b64url(buf: ArrayBuffer | Uint8Array): string {
  let bin = "";
  for (const b of buf instanceof Uint8Array ? buf : new Uint8Array(buf)) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function fromB64url(s: string): Uint8Array<ArrayBuffer> {
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "="));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/** Salt für die PRF-Auswertung des Passkeys: fest, damit derselbe Passkey immer denselben Schlüssel gibt */
export async function prfSalt(): Promise<ArrayBuffer> {
  return crypto.subtle.digest("SHA-256", enc.encode("fuck-db/profile-prf/v1"));
}

async function hkdf(secret: BufferSource, info: string): Promise<CryptoKey> {
  const base = await crypto.subtle.importKey("raw", secret, "HKDF", false, ["deriveKey", "deriveBits"]);
  return crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: enc.encode("fuck-db"), info: enc.encode(info) },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}

async function seal(key: CryptoKey, plain: Uint8Array<ArrayBuffer>, aad: string): Promise<string> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: enc.encode(aad) }, key, plain);
  return `v1.${b64url(iv)}.${b64url(ct)}`;
}

async function unseal(key: CryptoKey, sealed: string, aad: string): Promise<Uint8Array<ArrayBuffer>> {
  const [v, iv, ct] = sealed.split(".");
  if (v !== "v1" || !iv || !ct) throw new Error("Unbekanntes Format");
  try {
    const plain = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: fromB64url(iv), additionalData: enc.encode(aad) },
      key,
      fromB64url(ct),
    );
    return new Uint8Array(plain);
  } catch {
    throw new Error("Entschlüsseln fehlgeschlagen: falscher Schlüssel oder veränderte Daten");
  }
}

// --------------------------------------------------------------------------- Schlüssel
/** Schlüssel aus der PRF-Ausgabe eines Passkeys */
export const kekFromPrf = (prf: BufferSource) => hkdf(prf, "profile-kek/v1");

export async function newDek(): Promise<CryptoKey> {
  return crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
}

export async function wrapDek(dek: CryptoKey, kek: CryptoKey): Promise<string> {
  return seal(kek, new Uint8Array(await crypto.subtle.exportKey("raw", dek)), "dek/v1");
}

export async function unwrapDek(kek: CryptoKey, wrapped: string): Promise<CryptoKey> {
  const raw = await unseal(kek, wrapped, "dek/v1");
  return crypto.subtle.importKey("raw", raw, "AES-GCM", true, ["encrypt", "decrypt"]);
}

// --------------------------------------------------------------------------- Profil
const profileAad = (userId: number) => `profile/v1/user/${userId}`; // an den Nutzer gebunden

export async function encryptProfile(dek: CryptoKey, userId: number, data: ProfileData): Promise<string> {
  return seal(dek, enc.encode(JSON.stringify(data)), profileAad(userId));
}

export async function decryptProfile(dek: CryptoKey, userId: number, sealed: string): Promise<ProfileData> {
  return JSON.parse(dec.decode(await unseal(dek, sealed, profileAad(userId))));
}

// --------------------------------------------------------------------------- Recovery-Code
// 20 Zufallsbytes (160 Bit) in Crockford-Base32: 32 Zeichen, in Vierergruppen. Kein Passwort, also auch
// keine langsame Ableitung nötig. Aus dem Code entstehen zwei getrennte Werte: der Schlüssel (bleibt im
// Browser) und `auth` (geht an den Server, der davon nur einen Hash speichert und so das Konto findet).
const B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
const CODE_BYTES = 20;

export function newRecoveryCode(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(CODE_BYTES));
  let bits = 0;
  let value = 0;
  let out = "";
  for (const b of bytes) {
    value = (value << 8) | b;
    bits += 8;
    while (bits >= 5) {
      out += B32[(value >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  return out.match(/.{4}/g)!.join("-");
}

/** Eingabe tolerant lesen: Kleinbuchstaben, Leerzeichen, O statt 0, I/L statt 1 */
export function parseRecoveryCode(input: string): Uint8Array<ArrayBuffer> {
  const s = input.toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
  if (s.length !== 32 || [...s].some((c) => !B32.includes(c)))
    throw new Error("Der Recovery-Code hat 32 Zeichen (Ziffern und Buchstaben).");
  const out = new Uint8Array(CODE_BYTES);
  let bits = 0;
  let value = 0;
  let i = 0;
  for (const c of s) {
    value = (value << 5) | B32.indexOf(c);
    bits += 5;
    if (bits >= 8) {
      out[i++] = (value >>> (bits - 8)) & 255;
      bits -= 8;
    }
  }
  return out;
}

export async function recoveryKeys(code: string): Promise<{ kek: CryptoKey; auth: string }> {
  const bytes = parseRecoveryCode(code);
  const base = await crypto.subtle.importKey("raw", bytes, "HKDF", false, ["deriveBits"]);
  const auth = await crypto.subtle.deriveBits(
    { name: "HKDF", hash: "SHA-256", salt: enc.encode("fuck-db"), info: enc.encode("recovery-auth/v1") },
    base,
    256,
  );
  return { kek: await hkdf(bytes, "recovery-kek/v1"), auth: b64url(auth) };
}

// --------------------------------------------------------------------------- Prüfungen
/** IBAN-Prüfsumme (ISO 13616, mod 97): fängt Tippfehler ab */
export function ibanValid(iban: string): boolean {
  const s = iban.replace(/\s/g, "").toUpperCase();
  if (!/^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$/.test(s)) return false;
  const digits = (s.slice(4) + s.slice(0, 4)).replace(/[A-Z]/g, (c) => String(c.charCodeAt(0) - 55));
  let rest = 0;
  for (const d of digits) rest = (rest * 10 + Number(d)) % 97;
  return rest === 1;
}

export function maskIban(iban: string): string {
  const s = iban.replace(/\s/g, "");
  return s.length < 8 ? "•".repeat(s.length) : `${s.slice(0, 4)} •••• •••• ${s.slice(-4)}`;
}
