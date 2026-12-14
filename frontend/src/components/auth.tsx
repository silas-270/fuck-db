"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import { KeyRound, Loader2 } from "lucide-react";

import {
  api,
  API_URL,
  getToken,
  onTokenChange,
  recover,
  signIn,
} from "@/lib/api";
import {
  addPasskeyKey,
  passkeysWithoutKey,
  unlockWithRecovery,
  type ProfileState,
} from "@/lib/profile";
import { Input } from "@/components/ui/input";
import { passkeyError, passkeysSupported } from "@/lib/passkey";
import { Button } from "@/components/ui/button";
import { ShellSkeleton } from "@/components/app-shell";
import { Logo } from "@/components/logo";
import { isMock } from "@/lib/mock";
import { unlockWithPrf } from "@/lib/profile";

function useToken(): string | null | undefined {
  // undefined = noch nicht gelesen (statischer Export rendert ohne localStorage vor)
  return React.useSyncExternalStore(onTokenChange, getToken, () => undefined);
}

/** Seiten, die ohne Anmeldung erreichbar sind (ohne Kopfleiste) */
export const PUBLIC_PATHS = ["/einladung"];

export function isPublicPath(pathname: string): boolean {
  const p = pathname.replace(/\/$/, "");
  return PUBLIC_PATHS.includes(p);
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  const token = useToken();
  const pathname = usePathname();
  if (isPublicPath(pathname)) return <>{children}</>;
  if (token === undefined) return <ShellSkeleton />;
  if (!token) return <Login />;
  return <>{children}</>;
}

/** Rahmen für Login und Einladung: Logo, Überschrift, schmale Spalte */
export function AuthFrame({
  title,
  lead,
  children,
}: {
  title: string;
  lead: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col">
      <main className="flex flex-1 items-center justify-center p-4">
        <div className="w-full max-w-sm">
          <Logo size="lg" />
          <h1 className="mt-10 text-2xl font-semibold tracking-tight">
            {title}
          </h1>
          <div className="mt-1 text-sm text-pretty text-muted-foreground">
            {lead}
          </div>
          {children}
          <p className="mt-8 text-xs text-muted-foreground">
            {isMock()
              ? "Mock-Daten: Anmelden ohne echten Passkey"
              : `Backend: ${API_URL}`}
          </p>
        </div>
      </main>
    </div>
  );
}

export function AuthError({ children }: { children: React.ReactNode }) {
  return (
    <p
      role="alert"
      className="rounded-lg bg-destructive/8 px-3 py-2 text-sm text-destructive"
    >
      {children}
    </p>
  );
}

function Login() {
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const supported = passkeysSupported() || isMock();

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      const r = await signIn();
      if (r) void unlockWithPrf(r.credentialId, r.prf);
    } catch (err) {
      setError(passkeyError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthFrame
      title="Bitte einsteigen."
      lead="Verspätungen erkennen, prüfen, Geld zurückholen."
    >
      <div className="mt-6 grid gap-4">
        {!supported && (
          <AuthError>
            Dieser Browser kann keine Passkeys. Bitte einen aktuellen Browser
            nehmen.
          </AuthError>
        )}
        {error && <AuthError>{error}</AuthError>}
        <Button
          size="lg"
          onClick={submit}
          disabled={busy || !supported}
          autoFocus
        >
          {busy ? <Loader2 className="animate-spin" /> : <KeyRound />}
          Mit Passkey anmelden
        </Button>
        <p className="text-sm text-muted-foreground">
          Neu hier? Konten gibt es nur mit Einladungslink.
        </p>
        <Recover />
      </div>
    </AuthFrame>
  );
}

/** Passkey weg: Recovery-Code → neuer Passkey fürs bestehende Konto, Profil gleich wieder entsperrt */
function Recover() {
  const [open, setOpen] = React.useState(false);
  const [code, setCode] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await recover(code);
    } catch (err) {
      setError(passkeyError(err));
      setBusy(false);
      return;
    }
    try {
      // Angemeldet. Profil mit dem Code öffnen und den neuen Passkey gleich als Schlüssel hinterlegen;
      // klappt das nicht (kein PRF), geht es später auf der Konto-Seite.
      await unlockWithRecovery(code);
      const fresh = passkeysWithoutKey(await api<ProfileState>("/api/profile"));
      if (fresh.length) await addPasskeyKey(fresh);
    } catch {}
  }

  if (!open)
    return (
      <button
        onClick={() => setOpen(true)}
        className="justify-self-start text-left text-sm text-muted-foreground hover:text-foreground hover:underline"
      >
        Passkey verloren? Mit Recovery-Code anmelden
      </button>
    );
  return (
    <form onSubmit={submit} className="grid gap-2 border-t pt-4">
      <p className="text-sm text-muted-foreground">
        Mit dem Recovery-Code legst du einen neuen Passkey für dein Konto an.
      </p>
      <Input
        value={code}
        onChange={(e) => setCode(e.target.value)}
        placeholder="XXXX-XXXX-…"
        aria-label="Recovery-Code"
        className="font-mono"
        autoComplete="off"
        spellCheck={false}
        autoFocus
      />
      {error && <AuthError>{error}</AuthError>}
      <Button type="submit" variant="outline" disabled={busy || !code.trim()}>
        {busy ? <Loader2 className="animate-spin" /> : <KeyRound />} Neuen
        Passkey anlegen
      </Button>
    </form>
  );
}
