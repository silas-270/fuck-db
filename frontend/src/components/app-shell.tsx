"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";
import { LogOut, TrainFront } from "lucide-react";

import { setToken } from "@/lib/api";
import { dateTime, minutesSince } from "@/lib/format";
import type { Status } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const NAV = [
  { href: "/", label: "Prüfen" },
  { href: "/strecken/", label: "Strecken" },
  { href: "/monat/", label: "Monat" },
];

export function useStatus() {
  return useSWR<Status>("/api/status", { refreshInterval: 30_000 });
}

/** Läuft der Tracker? Nur das interessiert: ok, oder was kaputt ist. */
export function health(st: Status): { ok: boolean; problem: string | null; since: string | null } {
  const tick = st.heartbeat.tick?.last_ok_at ?? null;
  const src = st.heartbeat.source;
  const age = minutesSince(tick, st.now);
  if (age === null || age > 5)
    return { ok: false, problem: "Der Tracker fragt gerade keine Züge ab.", since: tick };
  if (src?.last_error_at && (!src.last_ok_at || src.last_error_at > src.last_ok_at))
    return { ok: false, problem: "Die Bahn-Schnittstelle antwortet nicht.", since: src.last_ok_at };
  return { ok: true, problem: null, since: tick };
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { data: status } = useStatus();
  const norm = (p: string) => p.replace(/\/$/, "") || "/";
  const h = status && health(status);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 border-b bg-background/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-3xl items-center gap-3 px-4">
          <Link href="/" className="hidden items-center gap-2 font-semibold sm:flex" title="Verspätungs-Tracker">
            <span className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <TrainFront className="size-4" />
            </span>
          </Link>
          <nav className="-ml-2.5 flex items-center gap-0.5 text-sm sm:ml-0">
            {NAV.map((n) => {
              const active = norm(pathname) === norm(n.href);
              return (
                <Link
                  key={n.href}
                  href={n.href}
                  className={cn(
                    "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 transition-colors hover:text-foreground",
                    active ? "font-medium text-foreground" : "text-muted-foreground",
                  )}
                >
                  {n.label}
                  {n.href === "/" && !!status?.review && (
                    <span className="flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold text-primary-foreground tabular-nums">
                      {status.review}
                    </span>
                  )}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            {status?.demo && <Badge variant="warning">Demo</Badge>}
            {h && (
              <span
                className="flex size-8 items-center justify-center"
                title={h.ok ? `Läuft · letzter Abruf ${dateTime(h.since)}` : h.problem!}
              >
                <span className={cn("relative flex size-2", h.ok ? "text-success" : "text-sev-3")}>
                  {h.ok && <span className="absolute inline-flex size-full animate-ping rounded-full bg-current opacity-40" />}
                  <span className="relative inline-flex size-2 rounded-full bg-current" />
                </span>
              </span>
            )}
            <Button variant="ghost" size="icon-sm" onClick={() => setToken(null)} title="Abmelden">
              <LogOut className="text-muted-foreground" />
              <span className="sr-only">Abmelden</span>
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-8 sm:py-10">{children}</main>
    </div>
  );
}

/** Einheitlich auf allen Seiten: Titel links, höchstens eine Aktion rechts */
export function PageHeader({ title, children }: { title: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex min-h-9 items-center justify-between gap-4">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      {children}
    </div>
  );
}

/** Einheitliche Liste: ein Kasten, Zeilen mit Trennlinien */
export function List({ children }: { children: React.ReactNode }) {
  return <ul className="divide-y overflow-hidden rounded-xl border bg-background shadow-xs">{children}</ul>;
}

export function ListRow({ children }: { children: React.ReactNode }) {
  return <li className="flex items-center gap-4 px-4 py-3">{children}</li>;
}

export function EmptyState({ icon, title, children }: { icon: React.ReactNode; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed bg-background px-6 py-14 text-center">
      <div className="flex size-11 items-center justify-center rounded-full bg-primary/10 text-primary [&_svg]:size-5">
        {icon}
      </div>
      <div className="space-y-1">
        <p className="font-medium">{title}</p>
        {children && <div className="text-sm text-muted-foreground">{children}</div>}
      </div>
    </div>
  );
}
