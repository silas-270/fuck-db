"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";
import { CircleUserRound } from "lucide-react";

import { hm, dateTime, minutesSince } from "@/lib/format";
import type { Status } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Board, BoardSkeleton, Count } from "@/components/board";
import { LogoMark, Wordmark } from "@/components/logo";

/** Seitenbreite: nutzt auch ein halbes Browserfenster ganz aus, bleibt auf großen Schirmen lesbar */
export const WIDTH = "mx-auto max-w-6xl px-4 sm:px-6 lg:px-8";

const NAV = [
  { href: "/", label: "Tafel" },
  { href: "/strecken/", label: "Strecken" },
];

export function useStatus() {
  return useSWR<Status>("/api/status", { refreshInterval: 30_000 });
}

/** Läuft der Tracker? Nur das interessiert: ok, oder was kaputt ist. */
export function health(st: Status): {
  ok: boolean;
  problem: string | null;
  since: string | null;
} {
  const tick = st.heartbeat.tick?.last_ok_at ?? null;
  const src = st.heartbeat.source;
  const age = minutesSince(tick, st.now);
  if (age === null || age > 5)
    return {
      ok: false,
      problem: "Der Tracker fragt gerade keine Züge ab.",
      since: tick,
    };
  if (
    src?.last_error_at &&
    (!src.last_ok_at || src.last_error_at > src.last_ok_at)
  )
    return {
      ok: false,
      problem: "Die Bahn-Schnittstelle antwortet nicht.",
      since: src.last_ok_at,
    };
  return { ok: true, problem: null, since: tick };
}

/** Kopfleiste: Logo, Navigation, Status */
export function TopBar({ children }: { children?: React.ReactNode }) {
  return (
    <header className="sticky top-0 z-40 border-b bg-card dark:bg-background">
      <div className={cn(WIDTH, "flex h-16 items-center gap-1.5 sm:gap-6")}>
        <Link
          href="/"
          className="flex items-center gap-2 rounded-lg pr-1 outline-none focus-visible:ring-[3px] focus-visible:ring-ring"
          title="F*ckDB"
        >
          {/* so hoch wie die Navigationsfelder (h-9): 1.5em × 24px = 36px */}
          <LogoMark className="size-9 sm:hidden" />
          <Wordmark className="hidden text-2xl sm:inline-flex" />
        </Link>
        {children}
      </div>
    </header>
  );
}

export function StatusLight({ status }: { status: Status | undefined }) {
  const h = status && health(status);
  return (
    <span
      className="flex min-w-0 items-center justify-end gap-1.5 text-sm text-muted-foreground sm:min-w-20 sm:gap-2"
      title={
        h
          ? h.ok
            ? `Letzter Abruf ${dateTime(h.since)}`
            : h.problem!
          : undefined
      }
    >
      {h && (
        <>
          <span
            className={cn(
              "size-2 shrink-0 rounded-full",
              h.ok ? "bg-success" : "bg-sev-3",
            )}
          />
          {h.ok ? (
            <>
              <span className="trim-caps hidden min-[380px]:inline">Läuft</span>{" "}
              <span className="trim-caps hidden sm:inline">· {hm(h.since)}</span>
            </>
          ) : (
            <span className="trim-caps hidden font-medium text-destructive min-[380px]:inline">
              Störung
            </span>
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
        <nav className="flex items-center gap-0.5 sm:gap-1">
          {NAV.map((n) => {
            const active = norm(pathname) === norm(n.href);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-9 items-center gap-1.5 rounded-lg px-2 text-sm font-medium transition-colors outline-none focus-visible:ring-[3px] focus-visible:ring-ring sm:gap-2 sm:px-3",
                  active
                    ? "bg-accent text-foreground"
                    : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                )}
              >
                <span className="trim-caps">{n.label}</span>
                {n.href === "/" && !!status?.review && (
                  <Count n={status.review} />
                )}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
          {status?.demo && (
            <span
              className="rounded-md bg-gelb px-1.5 py-0.5 text-xs font-semibold text-gelb-foreground sm:px-2"
              title="Simulierte Züge"
            >
              Demo
            </span>
          )}
          <StatusLight status={status} />
          <Link
            href="/konto/"
            title="Konto"
            aria-current={norm(pathname) === "/konto" ? "page" : undefined}
            className={cn(
              "-mr-2 flex size-9 items-center justify-center rounded-lg transition-colors outline-none hover:bg-accent hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring",
              norm(pathname) === "/konto"
                ? "bg-accent text-foreground"
                : "text-muted-foreground",
            )}
          >
            <CircleUserRound className="size-4" />
            <span className="sr-only">Konto</span>
          </Link>
        </div>
      </TopBar>
      <main className={cn(WIDTH, "w-full flex-1 py-6 sm:py-8")}>
        {children}
      </main>
    </div>
  );
}

/** Platzhalter, solange noch nicht klar ist, ob jemand angemeldet ist: kein weißer Blitz */
export function ShellSkeleton() {
  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar />
      <main className={cn(WIDTH, "w-full flex-1 py-6 sm:py-8")}>
        <Board title="Monat">
          <BoardSkeleton rows={2} />
        </Board>
      </main>
    </div>
  );
}

/** Seitenkopf: Titel links, höchstens eine Aktion rechts */
export function PageHeader({
  title,
  children,
}: {
  title: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex min-h-10 flex-wrap items-center justify-between gap-3 sm:gap-4">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      {children}
    </div>
  );
}
