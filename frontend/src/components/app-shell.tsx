"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";
import { LogOut } from "lucide-react";

import { setToken } from "@/lib/api";
import { hm, dateTime, minutesSince } from "@/lib/format";
import type { Status } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Board, BoardSkeleton, Count } from "@/components/board";
import { LogoMark } from "@/components/logo";

const NAV = [
  { href: "/", label: "Tafel" },
  { href: "/strecken/", label: "Strecken" },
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

/** Kopfleiste im Stil eines Zugzielanzeigers */
function TopBar({ children }: { children?: React.ReactNode }) {
  return (
    <header className="sticky top-0 z-40 bg-tafel text-tafel-foreground">
      <div className="mx-auto flex h-14 max-w-3xl items-stretch gap-1 px-4 sm:gap-4">
        <Link
          href="/"
          className="flex items-center gap-2 pr-2 outline-none focus-visible:outline-2 focus-visible:outline-gelb"
          title="plus20"
        >
          <LogoMark className="ring-1 ring-tafel-foreground/15" />
          <span className="hidden font-display text-xl font-bold tracking-tight sm:inline">plus20</span>
        </Link>
        {children}
      </div>
    </header>
  );
}

function StatusLight({ status }: { status: Status | undefined }) {
  const h = status && health(status);
  return (
    <span
      className="flex w-24 items-center justify-end gap-1.5 caps text-tafel-foreground/80 sm:w-28"
      title={h ? (h.ok ? `Letzter Abruf ${dateTime(h.since)}` : h.problem!) : undefined}
    >
      {h && (
        <>
          <span className={cn("size-2 rounded-full", h.ok ? "bg-success" : "bg-sev-3")} />
          {h.ok ? (
            <>
              Läuft <span className="hidden text-tafel-foreground/60 sm:inline">{hm(h.since)}</span>
            </>
          ) : (
            <span className="text-tafel-foreground">Störung</span>
          )}
        </>
      )}
    </span>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { data: status } = useStatus();
  const norm = (p: string) => p.replace(/\/$/, "") || "/";

  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar>
        <nav className="flex items-stretch">
          {NAV.map((n) => {
            const active = norm(pathname) === norm(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-1.5 border-b-[3px] px-2.5 pt-[3px] font-display text-[17px] font-semibold transition-colors outline-none focus-visible:bg-tafel-foreground/10",
                  active
                    ? "border-gelb text-tafel-foreground"
                    : "border-transparent text-tafel-foreground/65 hover:text-tafel-foreground",
                )}
              >
                {n.label}
                {n.href === "/" && !!status?.review && <Count n={status.review} />}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {status?.demo && (
            <span className="rounded-sm bg-gelb px-1.5 py-0.5 caps text-gelb-foreground" title="Simulierte Züge">
              Demo
            </span>
          )}
          <StatusLight status={status} />
          <button
            onClick={() => setToken(null)}
            title="Abmelden"
            className="-mr-2 flex size-10 items-center justify-center rounded-sm text-tafel-foreground/65 transition-colors outline-none hover:bg-tafel-foreground/10 hover:text-tafel-foreground focus-visible:outline-2 focus-visible:outline-gelb"
          >
            <LogOut className="size-4" />
            <span className="sr-only">Abmelden</span>
          </button>
        </div>
      </TopBar>
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-6 sm:py-10">{children}</main>
      <footer className="mx-auto w-full max-w-3xl px-4 pb-6 text-xs text-muted-foreground">
        plus20 · inoffiziell, kein Angebot eines Eisenbahnunternehmens
      </footer>
    </div>
  );
}

/** Platzhalter, solange noch nicht klar ist, ob jemand angemeldet ist: kein weißer Blitz */
export function ShellSkeleton() {
  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-6 sm:py-10">
        <Board title="Zu prüfen">
          <BoardSkeleton rows={2} />
        </Board>
      </main>
    </div>
  );
}

/** Seitenkopf: Titel links, höchstens eine Aktion rechts */
export function PageHeader({ title, children }: { title: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-5 flex min-h-10 items-center justify-between gap-4">
      <h1 className="font-display text-3xl font-bold tracking-tight">{title}</h1>
      {children}
    </div>
  );
}
