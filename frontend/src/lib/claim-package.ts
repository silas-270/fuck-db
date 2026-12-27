// Antrag im Browser fertigstellen und signiert verschicken (ACCOUNTS.md, Schritt 4).
// Der Server liefert alles mit Platzhaltern ({{iban}} …); hier kommt das entschlüsselte Profil hinein, das
// EU-Formular wird mit pdf-lib ausgefüllt. Der Passkey signiert den Hash der fertigen Sendung; dieselbe
// Rechnung macht der Server (backend/src/tracker/package.py) und verschickt nur, wenn beides passt.

import {
  PDFBool,
  PDFCheckBox,
  PDFDict,
  PDFDocument,
  PDFName,
  PDFTextField,
  StandardFonts,
} from "pdf-lib";

import { api, API_URL, getToken } from "@/lib/api";
import { isMock } from "@/lib/mock";
import { getPasskey } from "@/lib/passkey";
import { tripsPdf, type TripsContent } from "@/lib/trips-pdf";
import { b64url, type ProfileData } from "@/lib/vault";

const enc = new TextEncoder();

export type ClaimPackage = {
  month: string;
  to: string;
  subject: string;
  body: string;
  form: { name: string; fields: Record<string, string> };
  appendix: { name: string; content: TripsContent };
  receipt: { name: string; sha256: string } | null;
  placeholders: string[];
};

export type BuiltClaim = {
  pkg: ClaimPackage;
  subject: string;
  body: string;
  appendix: Uint8Array<ArrayBuffer>;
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

/** fillIn für alle Texte in einem verschachtelten Wert */
function fillDeep<T>(x: T, values: Record<string, string>): T {
  if (typeof x === "string") return fillIn(x, values) as T;
  if (Array.isArray(x)) return x.map((y) => fillDeep(y, values)) as T;
  if (x && typeof x === "object")
    return Object.fromEntries(
      Object.entries(x).map(([k, y]) => [k, fillDeep(y, values)]),
    ) as T;
  return x;
}

async function fetchTemplate(): Promise<ArrayBuffer | null> {
  if (isMock()) return null; // Mock: kein echtes Formular
  const res = await fetch(`${API_URL}/api/claim/template`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  });
  if (!res.ok) throw new Error("Formularvorlage nicht abrufbar");
  return res.arrayBuffer();
}

/** EU-Formular ausfüllen. Die Darstellung kommt fest ins PDF, sonst sähe jemand mit einem einfachen Betrachter
 *  leere Felder und Kästchen. Nur bei Zeichen, die die Schrift nicht hat (z. B. ł), soll der Betrachter selbst
 *  zeichnen (NeedAppearances): Manche verlieren dabei die Kreuze. */
export async function fillForm(
  template: ArrayBuffer,
  fields: Record<string, string>,
): Promise<Uint8Array<ArrayBuffer>> {
  const doc = await PDFDocument.load(template);
  const form = doc.getForm();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  let redraw = false;
  for (const [name, value] of Object.entries(fields)) {
    const f = form.getField(name); // wirft, wenn die Vorlage das Feld nicht hat: lieber laut scheitern
    if (f instanceof PDFCheckBox) {
      if (value !== "/Off") {
        f.check();
        f.defaultUpdateAppearances(); // Haken als Linie statt aus einer Schrift, die fehlen kann
      }
    } else if (f instanceof PDFTextField) {
      f.setText(value);
      if (f.isMultiline()) f.setFontSize(10); // Abschnitt 6: die Vorlage sieht winzige 8 pt vor
      try {
        f.updateAppearances(font);
      } catch {
        redraw = true;
      }
    } else throw new Error(`Feld ${name}: unbekannter Typ`);
  }
  form.acroForm.dict.set(
    PDFName.of("NeedAppearances"),
    redraw ? PDFBool.True : PDFBool.False,
  );
  // Die Felder verweisen auf diese Schrift; ohne den Eintrag findet sie ein Betrachter beim Bearbeiten nicht
  form.acroForm.dict
    .lookupMaybe(PDFName.of("DR"), PDFDict)
    ?.lookupMaybe(PDFName.of("Font"), PDFDict)
    ?.set(PDFName.of(font.name), font.ref);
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
    appendix: await tripsPdf(fillDeep(pkg.appendix.content, v)),
    pdf: template ? await fillForm(template, fields) : enc.encode("%PDF-mock"),
    replyTo: profile.email,
    senderName: `${profile.first_name} ${profile.last_name}`.trim(),
  };
}

/** Alles in einem PDF, für Post oder Reisezentrum: Formular, Aufstellung und Rechnung */
export async function printable(
  b: BuiltClaim,
): Promise<Uint8Array<ArrayBuffer>> {
  if (isMock()) throw new Error("Im Mock-Modus gibt es kein Formular");
  // Seiten kommen ans ausgefüllte Formular; beim Kopieren in ein neues Dokument gingen die Felder verloren
  const doc = await PDFDocument.load(b.pdf);
  const trips = await PDFDocument.load(b.appendix);
  for (const p of await doc.copyPages(trips, trips.getPageIndices()))
    doc.addPage(p);
  if (b.pkg.receipt) await addReceipt(doc, b.pkg.month);
  return (await doc.save({
    updateFieldAppearances: false,
  })) as Uint8Array<ArrayBuffer>;
}

async function addReceipt(doc: PDFDocument, month: string) {
  const res = await fetch(`${API_URL}/api/receipts/${month}/file`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  });
  if (!res.ok) throw new Error("Rechnung nicht abrufbar");
  const type = res.headers.get("content-type") ?? "";
  const data = await res.arrayBuffer();
  if (type.includes("pdf")) {
    const src = await PDFDocument.load(data);
    for (const p of await doc.copyPages(src, src.getPageIndices()))
      doc.addPage(p);
  } else if (type.includes("png") || type.includes("jpeg")) {
    const img = type.includes("png")
      ? await doc.embedPng(data)
      : await doc.embedJpg(data);
    const page = doc.addPage([595, 842]);
    const s = img.scaleToFit(515, 762);
    page.drawImage(img, { x: 40, y: 802 - s.height, ...s });
  } else throw new Error("Diese Rechnung bitte einzeln drucken (GIF oder TIF)");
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
      appendix_pdf: toBase64(b.appendix),
    }),
  });
}
