"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";

import { api, ApiError, API_URL, basicToken, getToken, onTokenChange, setToken } from "@/lib/api";
import type { Status } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ShellSkeleton } from "@/components/app-shell";
import { Logo } from "@/components/logo";

function useToken(): string | null | undefined {
  // undefined = noch nicht gelesen (statischer Export rendert ohne localStorage vor)
  return React.useSyncExternalStore(onTokenChange, getToken, () => undefined);
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  const token = useToken();
  if (token === undefined) return <ShellSkeleton />;
  if (!token) return <Login />;
  return <>{children}</>;
}

function Login() {
  const [user, setUser] = React.useState("admin");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const token = basicToken(user, password);
    try {
      await api<Status>("/api/status", {}, token);
      setToken(token);
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? "Benutzer oder Passwort falsch." : (err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <div className="h-2 bg-tafel" />
      <main className="flex flex-1 items-center justify-center p-4">
        <div className="w-full max-w-sm">
          <Logo size="lg" />
          <h1 className="mt-8 font-display text-3xl font-bold">Bitte einsteigen.</h1>
          <p className="mt-1 text-sm text-muted-foreground">Verspätungen erkennen, prüfen, Geld zurückholen.</p>
          <form onSubmit={submit} className="mt-6 grid gap-4">
            <div className="grid gap-2">
              <Label htmlFor="user" className="caps text-muted-foreground">
                Benutzer
              </Label>
              <Input id="user" value={user} onChange={(e) => setUser(e.target.value)} autoComplete="username" />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="password" className="caps text-muted-foreground">
                Passwort
              </Label>
              <Input
                id="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                autoFocus
                aria-invalid={!!error || undefined}
              />
            </div>
            {error && (
              <p role="alert" className="border-l-4 border-destructive pl-3 text-sm">
                {error}
              </p>
            )}
            <Button type="submit" size="lg" disabled={busy}>
              {busy && <Loader2 className="animate-spin" />}
              Anmelden
            </Button>
          </form>
          <p className="mt-8 text-xs text-muted-foreground">Backend: {API_URL}</p>
        </div>
      </main>
    </div>
  );
}
