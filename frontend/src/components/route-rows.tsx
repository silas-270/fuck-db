import * as React from "react";
import { ChevronRight } from "lucide-react";

import type { RouteIdea } from "@/lib/types";
import { LineBadge, Route } from "@/components/bits";
import { Ticket } from "@/components/ticket";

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

/** Eine Route als Ticket: oben Start und Ziel, darunter je Weg ein Abschnitt mit Umstiegen und Linien und
    seiner Aktion daneben. `footer`: Knöpfe über die ganze Breite (Vorschlag). */
export function RouteRow<T extends RouteIdea>({
  ways,
  actions,
  footer,
}: {
  ways: T[];
  actions?: (r: T) => React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <li className="animate-in duration-200 fade-in-0">
      <Ticket className="flex-col">
        <p className="cut-b bg-tafel-hi px-4 py-3.5 text-lg leading-tight text-pretty break-words">
          <RouteTitle r={ways[0]} />
        </p>
        <div className="cut-t bg-tafel px-4 py-1.5">
          <ul className="divide-y divide-foreground/10">
            {ways.map((r) => (
              <li
                key={r.stops.map((s) => s.eva).join()}
                className="flex items-center gap-2 py-2.5"
              >
                <div className="min-w-0 flex-1 space-y-1.5">
                  <Way r={r} direct={ways.length > 1} />
                </div>
                {actions?.(r)}
              </li>
            ))}
          </ul>
          {footer && <div className="pt-1 pb-2.5">{footer}</div>}
        </div>
      </Ticket>
    </li>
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
