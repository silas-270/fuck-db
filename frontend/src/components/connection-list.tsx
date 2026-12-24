"use client";

import useSWR from "swr";
import Link from "next/link";
import { ArrowDown } from "lucide-react";

import type { Routes, SavedRoute, Station } from "@/lib/types";
import { cn } from "@/lib/utils";
import { ErrorNotice } from "@/components/board";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Start und Ziel, egal über welchen Weg: Alle Routen dazwischen sind eine Verbindung. */
export type Connection = {
  from: Station;
  to: Station;
  both: boolean;
  routes: SavedRoute[];
};

/** Routen nach Start- und Zielbahnhof zusammenfassen, Reihenfolge wie geliefert. Hin und zurück gehören
    zusammen, auch wenn sie als zwei Routen angelegt sind. Verschiedene Bahnhöfe einer Stadt bleiben getrennt. */
export function connections(routes: SavedRoute[]): Connection[] {
  const out = new Map<string, Connection>();
  for (const r of routes) {
    const from = r.stops[0];
    const to = r.stops[r.stops.length - 1];
    const key = [from.eva, to.eva].sort().join("|");
    const c = out.get(key);
    if (c) {
      c.routes.push(r);
      c.both ||= r.both || c.from.eva !== from.eva;
    } else {
      out.set(key, { from, to, both: r.both, routes: [r] });
    }
  }
  return [...out.values()];
}

/** „Hbf“ nur, wenn die Liste noch einen anderen Bahnhof derselben Stadt hat (München Hbf und München Ost) */
export function shortName(name: string, all: string[]): string {
  const city = name.replace(/ Hbf$/, "");
  return all.some((n) => n !== name && n.startsWith(`${city} `)) ? name : city;
}

/** Startseite: auf welcher Verbindung man gerade unterwegs ist. Je Verbindung ein großes Fallblatt. */
export function ConnectionList({
  onPick,
}: {
  onPick?: (c: Connection) => void;
}) {
  const { data, error, mutate } = useSWR<Routes>("/api/routes");
  const list = connections(data?.routes ?? []);
  const names = list.flatMap((c) => [c.from.name, c.to.name]);

  return (
    <section className="sm:pt-4">
      <h1 className="mt-1 mb-6 text-3xl font-bold tracking-tight text-balance sm:mb-8 sm:text-4xl">
        Wo bist du unterwegs?
      </h1>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <div className={GRID} aria-busy>
          <Skeleton className="h-36 rounded-2xl" />
          <Skeleton className="h-36 rounded-2xl" />
        </div>
      ) : list.length === 0 ? (
        <Button asChild>
          <Link href="/strecken/">Route anlegen</Link>
        </Button>
      ) : (
        <ul className={GRID}>
          {list.map((c, i) => (
            <li
              key={`${c.from.eva}|${c.to.eva}`}
              className="animate-flap"
              style={{ animationDelay: `${i * 70}ms`, animationFillMode: "backwards" }}
            >
              <ConnectionFlap
                from={shortName(c.from.name, names)}
                to={shortName(c.to.name, names)}
                both={c.both}
                onClick={() => onPick?.(c)}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const GRID = "grid gap-6 sm:grid-cols-2 lg:grid-cols-3";

/** Fallblatt wie im Logo: oben das eine Ende, unten das andere, dazwischen das Scharnier */
function ConnectionFlap({
  from,
  to,
  both,
  onClick,
}: {
  from: string;
  to: string;
  both: boolean;
  onClick: () => void;
}) {
  const half =
    "flex min-h-16 flex-1 items-center px-6 py-3 transition-colors";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`${from} ${both ? "und" : "nach"} ${to}`}
      className="group relative flex h-full w-full flex-col overflow-hidden rounded-2xl text-left text-[1.375rem] leading-tight font-semibold tracking-tight text-tafel-foreground outline-none transition-transform focus-visible:ring-[3px] focus-visible:ring-ring active:scale-[0.98]"
    >
      <span
        className={cn(
          half,
          "bg-[oklch(from_var(--tafel)_calc(l+0.035)_calc(c+0.015)_h)] group-hover:bg-[oklch(from_var(--tafel)_calc(l+0.075)_calc(c+0.02)_h)]",
        )}
      >
        <span className="min-w-0 break-words">{from}</span>
      </span>
      <span
        className={cn(
          half,
          "border-t-2 border-background bg-tafel group-hover:bg-[oklch(from_var(--tafel)_calc(l+0.04)_calc(c+0.01)_h)]",
        )}
      >
        <span className="min-w-0 break-words">{to}</span>
        {!both && (
          <ArrowDown className="ml-auto size-6 shrink-0 text-gelb" aria-hidden />
        )}
      </span>
      {/* Scharnier: links und rechts eingehängt */}
      <span
        aria-hidden
        className="absolute top-1/2 left-0 h-5 w-2 -translate-y-1/2 rounded-r-sm bg-background"
      />
      <span
        aria-hidden
        className="absolute top-1/2 right-0 h-5 w-2 -translate-y-1/2 rounded-l-sm bg-background"
      />
    </button>
  );
}
