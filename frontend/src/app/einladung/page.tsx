"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";
import { KeyRound, Loader2 } from "lucide-react";

import { api, ApiError, register } from "@/lib/api";
import { passkeyError, passkeysSupported } from "@/lib/passkey";
import { isMock } from "@/lib/mock";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AuthFrame } from "@/components/auth";
import { FormError } from "@/components/banner";
import { signedIn } from "@/lib/profile";

type InviteInfo = { note: string; expires_at: string };

function subscribeHash(l: () => void) {
  window.addEventListener("hashchange", l);
  return () => window.removeEventListener("hashchange", l);
}

/** Einladungslink: /einladung/#<token>. Das Token steht im Fragment und erreicht so nie einen Server-Log. */
export default function InvitePage() {
  const router = useRouter();
  // undefined = noch nicht gelesen (statischer Export rendert ohne window vor)
  const token = React.useSyncExternalStore(
    subscribeHash,
    () => window.location.hash.slice(1),
    () => undefined,
  );
  const { data: invite, error: inviteError } = useSWR<InviteInfo, Error>(
    token ? ["invite", token] : null,
    () =>
      api<InviteInfo>(
        "/api/auth/invite",
        { method: "POST", body: JSON.stringify({ token }) },
        null,
      ),
    { revalidateOnFocus: false }, // nach dem Einlösen nicht nochmal prüfen
  );
  const [name, setName] = React.useState<string | null>(null); // null = Vorschlag aus der Einladung
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [done, setDone] = React.useState(false); // eingelöst: nicht mehr prüfen, nur noch weiterleiten
  const supported = passkeysSupported() || isMock();

  const state =
    done || token === undefined || (token && !invite && !inviteError)
      ? "checking"
      : invite
        ? "ready"
        : "invalid";
  const problem = !token
    ? "Im Link fehlt die Einladung. Bitte den ganzen Link öffnen."
    : inviteError instanceof ApiError && inviteError.status === 404
      ? "Diese Einladung gilt nicht mehr: abgelaufen oder schon benutzt. Bitte um einen neuen Link."
      : inviteError?.message;
  const shownName = name ?? invite?.note ?? "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      signedIn(await register(token, shownName));
      setDone(true);
      router.replace("/willkommen/"); // ersetzt den Verlaufseintrag: das Token verschwindet mit
      return;
    } catch (err) {
      setError(passkeyError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthFrame
      title="Du bist eingeladen."
      lead="Dein Konto ist ein Passkey: Fingerabdruck oder Gesicht statt Passwort. Er wird über iCloud bzw. Google auf deine anderen Geräte übertragen."
    >
      {state === "checking" && (
        <p className="mt-6 flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" />{" "}
          {done ? "Angemeldet, einen Moment …" : "Einladung wird geprüft …"}
        </p>
      )}
      {state === "invalid" && (
        <div className="mt-6">
          <FormError>{problem}</FormError>
        </div>
      )}
      {state === "ready" && (
        <form onSubmit={submit} className="mt-6 grid gap-4">
          {!supported && (
            <FormError>
              Dieser Browser kann keine Passkeys. Bitte einen aktuellen Browser
              nehmen.
            </FormError>
          )}
          <div className="grid gap-2">
            <Label htmlFor="name" className="text-sm font-medium">
              Dein Name
            </Label>
            <Input
              id="name"
              value={shownName}
              onChange={(e) => setName(e.target.value)}
              autoComplete="name"
              maxLength={60}
              required
              autoFocus
            />
            <p className="text-xs text-muted-foreground">
              So heißt der Passkey auf deinem Gerät.
            </p>
          </div>
          {error && <FormError>{error}</FormError>}
          <Button
            type="submit"
            size="lg"
            busy={busy}
            disabled={!supported || !shownName.trim()}
          >
            <KeyRound />
            Passkey erstellen
          </Button>
        </form>
      )}
    </AuthFrame>
  );
}
