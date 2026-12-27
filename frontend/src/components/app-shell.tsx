"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";
import {
  ArrowLeft,
  CalendarDays,
  CircleUserRound,
  Route as RouteIcon,
  Ticket,
} from "lucide-react";

import { minutesSince } from "@/lib/format";
import type { Status } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Board, BoardSkeleton } from "@/components/board";
import { Wordmark } from "@/components/logo";

/** Seitenbreite: nutzt auch ein halbes Browserfenster ganz aus, bleibt auf großen Schirmen lesbar */
export const WIDTH = "mx-auto max-w-6xl px-4 sm:px-6 lg:px-8";

const NAV = [
  { href: "/", label: "Tafel", icon: Ticket },
  { href: "/monat/", label: "Monat", icon: CalendarDays },
  { href: "/strecken/", label: "Routen", icon: RouteIcon },
  { href: "/konto/", label: "Konto", icon: CircleUserRound },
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
      problem: "Tracker steht",
      since: tick,
    };
  if (
    src?.last_error_at &&
    (!src.last_ok_at || src.last_error_at > src.last_ok_at)
  )
    return {
      ok: false,
      problem: "Bahn antwortet nicht",
      since: src.last_ok_at,
    };
  return { ok: true, problem: null, since: tick };
}

/** Kopfleiste. Am Handy nur das Logo (navigiert wird unten), ab sm fest und mit Navigation */
export function TopBar({
  children,
  className,
}: {
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("z-40 bg-background sm:sticky sm:top-0", className)}>
      <div className={cn(WIDTH, "flex h-16 items-center gap-1.5 sm:gap-6")}>
        <Link
          href="/"
          className="flex items-center rounded-sm outline-none focus-visible:focus-ring focus-visible:outline-offset-4"
          title="F*ckDB"
        >
          <Wordmark className="text-xl sm:text-2xl" />
        </Link>
        {children}
      </div>
    </header>
  );
}

const norm = (p: string) => p.replace(/\/$/, "") || "/";
/** Unterseiten der Tafel: am Handy eigene Kopfzeile (SubTitle) statt Logo */
const isSub = (p: string) => /^\/(unterwegs|suche|eintragen)/.test(norm(p));

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { data: status } = useStatus();
  const sub = isSub(pathname);
  const isActive = (href: string) =>
    norm(pathname) === norm(href) || (href === "/" && sub);

  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar className={cn(sub && "max-sm:hidden")}>
        <nav className="flex items-center gap-1 max-sm:hidden">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              aria-current={isActive(n.href) ? "page" : undefined}
              className={cn(
                "flex h-10 items-center rounded-xl px-3 text-sm font-medium transition-colors outline-none focus-visible:focus-ring focus-visible:outline-offset-2",
                isActive(n.href)
                  ? "bg-secondary text-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground",
              )}
            >
              <span className="trim-caps">{n.label}</span>
            </Link>
          ))}
        </nav>
        {status?.demo && (
          <span
            className="ml-auto rounded-md bg-gelb px-2 py-0.5 text-xs font-semibold text-gelb-foreground"
            title="Simulierte Züge"
          >
            Demo
          </span>
        )}
      </TopBar>
      <main
        className={cn(
          WIDTH,
          "w-full flex-1 pt-3 pb-[calc(6rem+env(safe-area-inset-bottom))] sm:py-8",
          sub && "max-sm:pt-0",
        )}
      >
        {children}
      </main>
      <nav className="tabbar fixed inset-x-0 bottom-0 z-40 bg-card pb-[env(safe-area-inset-bottom)] sm:hidden">
        <div className="grid h-16 grid-cols-4">
          {NAV.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              aria-current={isActive(href) ? "page" : undefined}
              className={cn(
                "flex flex-col items-center justify-center gap-1 text-xs font-medium transition-colors outline-none focus-visible:bg-accent",
                isActive(href) ? "text-primary" : "text-muted-foreground",
              )}
            >
              <Icon className="size-6" strokeWidth={isActive(href) ? 2.25 : 1.75} />
              {label}
            </Link>
          ))}
        </div>
      </nav>
    </div>
  );
}

/** Platzhalter, solange noch nicht klar ist, ob jemand angemeldet ist: kein weißer Blitz */
export function ShellSkeleton() {
  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar />
      <main className={cn(WIDTH, "w-full flex-1 pt-3 sm:py-8")}>
        <Board title="Monat">
          <BoardSkeleton rows={2} />
        </Board>
      </main>
    </div>
  );
}

/** Überschrift einer Hauptseite, überall gleich groß */
export const TITLE = "text-[1.625rem] leading-tight font-bold tracking-tight sm:text-3xl";

/** Seitenkopf: Titel links, höchstens eine Aktion rechts */
export function PageHeader({
  title,
  children,
}: {
  title: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex min-h-11 items-center justify-between gap-3">
      <h1 className={cn(TITLE, "min-w-0 break-words")}>{title}</h1>
      {children}
    </div>
  );
}

/** Kopf einer Unterseite. Am Handy die Kopfzeile selbst: fest oben, Pfeil in voller Tippgröße, Titel auf
    derselben Zeile. Ab sm eine normale Überschrift unter der Leiste. */
export function SubTitle({
  href,
  children,
}: {
  href: string;
  children: React.ReactNode;
}) {
  return (
    <div className="sticky top-0 z-30 -mx-4 mb-3 flex h-16 items-center gap-1 bg-background px-1.5 sm:static sm:mx-0 sm:mb-6 sm:h-auto sm:gap-3 sm:px-0">
      <Link
        href={href}
        aria-label="Zurück"
        className="flex size-12 shrink-0 items-center justify-center rounded-xl outline-none hover:bg-accent focus-visible:focus-ring focus-visible:outline-offset-2 sm:size-10 sm:bg-secondary"
      >
        <ArrowLeft className="size-6 sm:size-5" />
      </Link>
      <h1 className="text-xl font-semibold tracking-tight sm:text-3xl sm:font-bold">
        {children}
      </h1>
    </div>
  );
}
