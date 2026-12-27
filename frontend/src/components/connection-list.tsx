"use client";

import useSWR from "swr";
import Link from "next/link";

import type { Routes, SavedRoute, Station } from "@/lib/types";
import { TITLE } from "@/components/app-shell";
import { ErrorNotice } from "@/components/board";
import { ConnectionTicket } from "@/components/ticket";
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

/** Startseite: auf welcher Verbindung man gerade unterwegs ist. Je Verbindung ein Ticket. */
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
      <h1 className={`${TITLE} mb-5 text-balance sm:mb-8`}>
        Wo bist du unterwegs?
      </h1>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <div className={GRID} aria-busy>
          <Skeleton className="h-30 rounded-2xl" />
          <Skeleton className="h-30 rounded-2xl" />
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
              <ConnectionTicket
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

const GRID = "grid gap-4 sm:grid-cols-2 lg:grid-cols-3";
