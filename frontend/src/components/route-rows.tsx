import * as React from "react";
import { ChevronRight } from "lucide-react";

import type { RouteIdea } from "@/lib/types";
import { BoardRow } from "@/components/board";
import { LineBadge, Route } from "@/components/bits";

/** Wege mit gleichem Start und Ziel zusammen, Reihenfolge wie geliefert */
export function groupWays<T extends RouteIdea>(routes: T[]): T[][] {
  const groups = new Map<string, T[]>();
  for (const r of routes) {
    const key = [r.stops[0].eva, r.stops[r.stops.length - 1].eva, r.both].join("|");
    const g = groups.get(key);
    if (g) g.push(r);
    else groups.set(key, [r]);
  }
  return [...groups.values()];
}

export function RouteTitle({ r }: { r: RouteIdea }) {
  return (
    <Route
      from={r.stops[0].name}
      to={r.stops[r.stops.length - 1].name}
      both={r.both}
    />
  );
}

/** Start und Ziel, darunter je Weg die Umstiege und Linien, rechts `actions` */
export function RouteRow<T extends RouteIdea>({
  ways,
  actions,
}: {
  ways: T[];
  actions: (r: T) => React.ReactNode;
}) {
  const title = (
    <p className="text-pretty break-words">
      <RouteTitle r={ways[0]} />
    </p>
  );
  if (ways.length === 1)
    return (
      <BoardRow className="flex-wrap sm:flex-nowrap">
        <div className="min-w-0 flex-1 space-y-1.5">
          {title}
          <Way r={ways[0]} />
        </div>
        {actions(ways[0])}
      </BoardRow>
    );
  return (
    <BoardRow>
      <div className="min-w-0 flex-1">
        {title}
        <ul className="divide-y divide-rule">
          {ways.map((r) => (
            <li
              key={r.stops.map((s) => s.eva).join()}
              className="flex items-center gap-3 py-2.5 last:pb-0 sm:gap-5"
            >
              <div className="min-w-0 flex-1 space-y-1.5">
                <Way r={r} direct />
              </div>
              {actions(r)}
            </li>
          ))}
        </ul>
      </div>
    </BoardRow>
  );
}

function Way({ r, direct }: { r: RouteIdea; direct?: boolean }) {
  const via = r.stops.slice(1, -1).map((s) => s.name);
  return (
    <>
      {(via.length > 0 || direct) && (
        <p className="text-sm text-pretty text-muted-foreground">
          {via.length ? `über ${via.join(", ")}` : "direkt"}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-1">
        {r.lines.map((lines, i) => (
          <React.Fragment key={i}>
            {i > 0 && (
              <ChevronRight className="size-3.5 text-muted-foreground" />
            )}
            {lines.map((l) => (
              <LineBadge key={l} name={l} />
            ))}
          </React.Fragment>
        ))}
      </div>
    </>
  );
}
