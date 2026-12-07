"use client";

import * as React from "react";
import { TrainFront, Loader2 } from "lucide-react";

import { api, ApiError, API_URL, basicToken, getToken, onTokenChange, setToken } from "@/lib/api";
import type { Status } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

function useToken(): string | null | undefined {
  // undefined = noch nicht gelesen (statischer Export rendert ohne localStorage vor)
  return React.useSyncExternalStore(onTokenChange, getToken, () => undefined);
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  const token = useToken();
  if (token === undefined) return null;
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
    <div className="flex min-h-dvh items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <TrainFront className="size-5" />
          </div>
          <CardTitle className="text-xl">Verspätungs-Tracker</CardTitle>
          <CardDescription>Anmelden, um Verspätungen zu prüfen.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="grid gap-4">
            <div className="grid gap-2">
              <Label htmlFor="user">Benutzer</Label>
              <Input id="user" value={user} onChange={(e) => setUser(e.target.value)} autoComplete="username" />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="password">Passwort</Label>
              <Input
                id="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                autoFocus
              />
            </div>
            {error && <p className="text-sm text-destructive">{error}</p>}
            <Button type="submit" disabled={busy}>
              {busy && <Loader2 className="animate-spin" />}
              Anmelden
            </Button>
            <p className="text-center text-xs text-muted-foreground">Backend: {API_URL}</p>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
