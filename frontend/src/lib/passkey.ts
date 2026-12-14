// Passkeys (WebAuthn): Der Server liefert die Optionen als JSON (Base64url), der Browser braucht Bytes.
// Bewusst ohne PublicKeyCredential.parse*FromJSON/toJSON: noch nicht in allen Browsern vorhanden.

type Json = Record<string, unknown>;

function fromB64url(s: string): ArrayBuffer {
  const b64 = s
    .replace(/-/g, "+")
    .replace(/_/g, "/")
    .padEnd(Math.ceil(s.length / 4) * 4, "=");
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

function toB64url(buf: ArrayBuffer): string {
  let bin = "";
  for (const b of new Uint8Array(buf)) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

type Descriptor = {
  id: string;
  type: "public-key";
  transports?: AuthenticatorTransport[];
};

const descriptors = (list?: Descriptor[]) =>
  list?.map((d) => ({ ...d, id: fromB64url(d.id) }));

export function passkeysSupported(): boolean {
  return typeof window !== "undefined" && !!window.PublicKeyCredential;
}

/** Klare Meldung statt DOMException-Kauderwelsch; null = Nutzer hat abgebrochen */
export function passkeyError(e: unknown): string | null {
  if (e instanceof DOMException) {
    if (e.name === "NotAllowedError" || e.name === "AbortError") return null;
    if (e.name === "InvalidStateError")
      return "Auf diesem Gerät gibt es schon einen Passkey für dieses Konto.";
    if (e.name === "SecurityError")
      return "Passkeys gehen nur über HTTPS oder localhost.";
  }
  return e instanceof Error ? e.message : String(e);
}

/** Passkey anlegen und gleich die PRF-Ausgabe abfragen (manche Passkeys liefern sie schon hier; sonst
 *  holt eine zweite Bestätigung sie direkt). prf = null: dieser Passkey kann das Profil nicht entsperren. */
export async function createPasskey(
  options: Json,
  salt: ArrayBuffer,
): Promise<{
  credential: Json;
  credentialId: string;
  prf: ArrayBuffer | null;
}> {
  const o = options as unknown as PublicKeyCredentialCreationOptions & {
    challenge: string;
    user: { id: string; name: string; displayName: string };
    excludeCredentials?: Descriptor[];
  };
  const cred = (await navigator.credentials.create({
    publicKey: {
      ...o,
      challenge: fromB64url(o.challenge),
      user: { ...o.user, id: fromB64url(o.user.id) },
      excludeCredentials: descriptors(o.excludeCredentials),
      // PRF: daraus entsteht der Schlüssel fürs Profil (profile.ts)
      extensions: {
        prf: { eval: { first: salt } },
      } as AuthenticationExtensionsClientInputs,
    },
  })) as PublicKeyCredential | null;
  if (!cred) throw new Error("Kein Passkey erstellt");
  const r = cred.response as AuthenticatorAttestationResponse;
  const ext = cred.getClientExtensionResults() as {
    prf?: { enabled?: boolean; results?: { first?: ArrayBuffer } };
  };
  const credentialId = toB64url(cred.rawId);
  const credential = {
    id: cred.id,
    rawId: toB64url(cred.rawId),
    type: cred.type,
    response: {
      clientDataJSON: toB64url(r.clientDataJSON),
      attestationObject: toB64url(r.attestationObject),
      transports: r.getTransports?.() ?? [],
    },
    clientExtensionResults: {},
  };
  let prf = ext.prf?.results?.first ?? null;
  if (!prf && ext.prf?.enabled) {
    // kann PRF, liefert es aber erst bei einer Anmeldung: einmal bestätigen lassen
    prf = await prfEval([credentialId], salt)
      .then((r) => r.prf)
      .catch(() => null);
  }
  return { credential, credentialId, prf };
}

export async function getPasskey(options: Json): Promise<Json> {
  return (await getPasskeyWithPrf(options, null)).credential;
}

/** Wie getPasskey, aber in derselben Abfrage auch die PRF-Ausgabe für `salt` holen (Login entsperrt
 *  so gleich das Profil). prf ist null, wenn der Passkey das nicht kann. */
export async function getPasskeyWithPrf(
  options: Json,
  salt: ArrayBuffer | null,
): Promise<{
  credential: Json;
  credentialId: string;
  prf: ArrayBuffer | null;
}> {
  const o = options as unknown as PublicKeyCredentialRequestOptions & {
    challenge: string;
    allowCredentials?: Descriptor[];
  };
  const cred = (await navigator.credentials.get({
    publicKey: {
      ...o,
      challenge: fromB64url(o.challenge),
      allowCredentials: descriptors(o.allowCredentials),
      ...(salt && {
        extensions: {
          prf: { eval: { first: salt } },
        } as AuthenticationExtensionsClientInputs,
      }),
    },
  })) as PublicKeyCredential | null;
  if (!cred) throw new Error("Kein Passkey gewählt");
  const ext = cred.getClientExtensionResults() as {
    prf?: { results?: { first?: ArrayBuffer } };
  };
  console.info("[profil] Passkey-Abfrage", {
    salzMitgeschickt: !!salt,
    prf: !!ext.prf?.results?.first,
    ext: Object.keys(ext),
  });
  return {
    credential: assertionJson(cred),
    credentialId: toB64url(cred.rawId),
    prf: ext.prf?.results?.first ?? null,
  };
}

function assertionJson(cred: PublicKeyCredential): Json {
  const r = cred.response as AuthenticatorAssertionResponse;
  return {
    id: cred.id,
    rawId: toB64url(cred.rawId),
    type: cred.type,
    response: {
      clientDataJSON: toB64url(r.clientDataJSON),
      authenticatorData: toB64url(r.authenticatorData),
      signature: toB64url(r.signature),
      userHandle: r.userHandle ? toB64url(r.userHandle) : null,
    },
    clientExtensionResults: {},
  };
}

export class PrfUnsupported extends Error {
  constructor() {
    super(
      "Dieser Passkey kann keinen Schlüssel liefern (PRF). Mit dem Recovery-Code geht es trotzdem.",
    );
  }
}

/** Passkey bestätigen lassen und seine PRF-Ausgabe holen: daraus entsteht der Schlüssel fürs Profil.
 *  Nur lokal, der Server prüft hier nichts (die Challenge ist zufällig). */
export async function prfEval(
  credentialIds: string[],
  salt: ArrayBuffer,
): Promise<{ credentialId: string; prf: ArrayBuffer }> {
  const cred = (await navigator.credentials.get({
    publicKey: {
      challenge: crypto.getRandomValues(new Uint8Array(32)),
      allowCredentials: credentialIds.map((id) => ({
        id: fromB64url(id),
        type: "public-key" as const,
      })),
      userVerification: "required",
      extensions: {
        prf: { eval: { first: salt } },
      } as AuthenticationExtensionsClientInputs,
    },
  })) as PublicKeyCredential | null;
  if (!cred) throw new Error("Kein Passkey gewählt");
  const ext = cred.getClientExtensionResults() as {
    prf?: { results?: { first?: ArrayBuffer } };
  };
  const prf = ext.prf?.results?.first;
  if (!prf) throw new PrfUnsupported();
  return { credentialId: toB64url(cred.rawId), prf };
}
