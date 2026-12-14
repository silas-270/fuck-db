// Antrag im Browser fertigstellen und signiert verschicken (ACCOUNTS.md, Schritt 4).
// Der Server liefert alles mit Platzhaltern ({{iban}} …); hier kommt das entschlüsselte Profil hinein, das
// EU-Formular wird mit pdf-lib ausgefüllt. Der Passkey signiert den Hash der fertigen Sendung; dieselbe
// Rechnung macht der Server (backend/src/tracker/package.py) und verschickt nur, wenn beides passt.

import {
  PDFBool,
  PDFCheckBox,
  PDFDocument,
  PDFName,
  PDFTextField,
} from "pdf-lib";

import { api, API_URL, getToken } from "@/lib/api";
import { isMock } from "@/lib/mock";
import { getPasskey } from "@/lib/passkey";
import { b64url, type ProfileData } from "@/lib/vault";

const enc = new TextEncoder();

export type ClaimPackage = {
  month: string;
  to: string;
  subject: string;
  body: string;
  form: { name: string; fields: Record<string, string> };
  appendix: { name: string; text: string };
  receipt: { name: string; sha256: string } | null;
  placeholders: string[];
};

export type BuiltClaim = {
  pkg: ClaimPackage;
  subject: string;
  body: string;
  appendix: string;
  pdf: Uint8Array<ArrayBuffer>;
  replyTo: string;
  senderName: string;
};

/** Wie euform.street_parts: "Musterstraße 1a" -> ["Musterstraße", "1a"] */
export function streetParts(street: string): [string, string] {
  const m = street
    .trim()
    .match(/^(.*?)[\s,]+(\d+\s*[a-zA-Z]?(?:\s*[-/]\s*\d+\s*[a-zA-Z]?)?)$/);
  return m ? [m[1], m[2].replace(/ /g, "")] : [street.trim(), ""];
}

export function placeholderValues(p: ProfileData): Record<string, string> {
  const [streetName, number] = streetParts(p.street);
  const full = `${p.first_name} ${p.last_name}`.trim();
  return {
    first_name: p.first_name,
    last_name: p.last_name,
    street: p.street,
    street_name: streetName,
    house_number: number,
    zip: p.zip,
    city: p.city,
    email: p.email,
    contract_number: p.contract_number,
    iban: p.iban,
    holder: p.account_holder || full,
  };
}

export function fillIn(text: string, values: Record<string, string>): string {
  const out = text.replace(/\{\{(\w+)\}\}/g, (m, k: string) =>
    k in values ? values[k] : m,
  );
  if (/\{\{\w+\}\}/.test(out))
    throw new Error("Unbekannter Platzhalter im Antrag");
  return out;
}

async function fetchTemplate(): Promise<ArrayBuffer | null> {
  if (isMock()) return null; // Mock: kein echtes Formular
  const res = await fetch(`${API_URL}/api/claim/template`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  });
  if (!res.ok) throw new Error("Formularvorlage nicht abrufbar");
  return res.arrayBuffer();
}

/** EU-Formular ausfüllen. Wie auf dem Server: Werte setzen, Darstellung macht der PDF-Betrachter
 *  (NeedAppearances), damit auch Namen mit Sonderzeichen gehen. */
export async function fillForm(
  template: ArrayBuffer,
  fields: Record<string, string>,
): Promise<Uint8Array<ArrayBuffer>> {
  const doc = await PDFDocument.load(template);
  const form = doc.getForm();
  for (const [name, value] of Object.entries(fields)) {
    const f = form.getField(name); // wirft, wenn die Vorlage das Feld nicht hat: lieber laut scheitern
    if (f instanceof PDFCheckBox) {
      if (value !== "/Off") f.check();
    } else if (f instanceof PDFTextField) {
      f.setText(value);
    } else throw new Error(`Feld ${name}: unbekannter Typ`);
  }
  form.acroForm.dict.set(PDFName.of("NeedAppearances"), PDFBool.True);
  return (await doc.save({
    updateFieldAppearances: false,
  })) as Uint8Array<ArrayBuffer>;
}

export async function buildClaim(
  month: string,
  profile: ProfileData,
): Promise<BuiltClaim> {
  const [pkg, template] = await Promise.all([
    api<ClaimPackage>(`/api/claim/package?month=${month}`),
    fetchTemplate(),
  ]);
  const v = placeholderValues(profile);
  const fields = Object.fromEntries(
    Object.entries(pkg.form.fields).map(([k, x]) => [k, fillIn(x, v)]),
  );
  return {
    pkg,
    subject: fillIn(pkg.subject, v),
    body: fillIn(pkg.body, v),
    appendix: fillIn(pkg.appendix.text, v),
    pdf: template ? await fillForm(template, fields) : enc.encode("%PDF-mock"),
    replyTo: profile.email,
    senderName: `${profile.first_name} ${profile.last_name}`.trim(),
  };
}

async function sha256Hex(
  data: string | Uint8Array<ArrayBuffer>,
): Promise<string> {
  const buf = await crypto.subtle.digest(
    "SHA-256",
    typeof data === "string" ? enc.encode(data) : data,
  );
  return [...new Uint8Array(buf)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/** Hash der Sendung: genau wie package.digest im Backend */
export async function claimDigest(b: BuiltClaim, cc: boolean): Promise<string> {
  if (!b.pkg.receipt) throw new Error("Die Rechnung fehlt");
  const lines = [
    "fuck-db/claim/v1",
    b.pkg.month,
    b.pkg.to,
    b.replyTo,
    cc ? "cc" : "no-cc",
    b.senderName,
    await sha256Hex(b.subject),
    await sha256Hex(b.body),
    `${b.pkg.form.name}:${await sha256Hex(b.pdf)}`,
    `${b.pkg.appendix.name}:${await sha256Hex(b.appendix)}`,
    `${b.pkg.receipt.name}:${b.pkg.receipt.sha256}`,
  ];
  return sha256Hex(lines.join("\n"));
}

function toBase64(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000)
    bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

/** Bestätigen und senden: Passkey signiert genau diese Sendung, erst dann verschickt der Server. */
export async function sendClaim(
  b: BuiltClaim,
  cc: boolean,
): Promise<{ sent_at: string }> {
  if (isMock())
    return api("/api/claim/send", {
      method: "POST",
      body: JSON.stringify({ month: b.pkg.month }),
    });
  const o = await api<{
    challenge_id: string;
    nonce: string;
    credentials: string[];
  }>("/api/claim/send/options", {
    method: "POST",
    body: JSON.stringify({ month: b.pkg.month }),
  });
  const digest = await claimDigest(b, cc);
  const challenge = await crypto.subtle.digest(
    "SHA-256",
    enc.encode(`${digest}|${o.nonce}`),
  );
  const credential = await getPasskey({
    challenge: b64url(challenge),
    allowCredentials: o.credentials.map((id) => ({ id, type: "public-key" })),
    userVerification: "required",
    timeout: 120000,
  });
  return api("/api/claim/send", {
    method: "POST",
    body: JSON.stringify({
      challenge_id: o.challenge_id,
      credential,
      month: b.pkg.month,
      reply_to: b.replyTo,
      cc,
      sender_name: b.senderName,
      subject: b.subject,
      body: b.body,
      form_pdf: toBase64(b.pdf),
      appendix: b.appendix,
    }),
  });
}
