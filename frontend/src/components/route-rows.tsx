import * as React from "react";

import type { RouteIdea } from "@/lib/types";
import { cn } from "@/lib/utils";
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

/** Routen mit gleichem Start und Ziel: je Weg ein kleiner Linienplan mit seiner Aktion (`actions`).
    `footer`: Knöpfe über die ganze Breite (Vorschlag). */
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
    <>
      {ways.map((r) => (
        <li key={r.stops.map((s) => s.eva).join()} className="px-4 py-3">
          <Plan r={r} action={actions?.(r)} />
          {footer && <div className="pt-2 pb-1">{footer}</div>}
        </li>
      ))}
    </>
  );
}

/** Halte untereinander an der Strecke, rechts die Linien, in die man dort einsteigt; am Ziel die Aktion */
function Plan({ r, action }: { r: RouteIdea; action?: React.ReactNode }) {
  const last = r.stops.length - 1;
  return (
    <ol aria-label={r.both ? "hin und zurück" : "nur hin"}>
      {r.stops.map((s, i) => {
        const end = i === 0 || i === last;
        return (
          <li key={s.eva} className="relative flex min-h-10 items-center gap-3">
            {i < last && (
              <span
                aria-hidden
                className="absolute top-1/2 left-[5px] h-full w-0.5 bg-primary/35"
              />
            )}
            <span
              aria-hidden
              className={cn(
                "relative shrink-0 rounded-full border-primary",
                end
                  ? "size-3 bg-primary"
                  : "mx-px size-2.5 border-2 bg-card",
              )}
            />
            <span
              className={cn(
                "min-w-0 flex-1 text-pretty break-words sm:w-56 sm:flex-none",
                end ? "font-semibold" : "text-muted-foreground",
              )}
            >
              {s.name}
              {i === last && !r.both && (
                <span className="font-normal text-muted-foreground">
                  {" "}
                  · nur hin
                </span>
              )}
            </span>
            {i < last ? (
              <span className="flex max-w-[55%] flex-wrap justify-end gap-1 sm:justify-start">
                {r.lines[i]?.map((l) => (
                  <LineBadge key={l} name={l} />
                ))}
              </span>
            ) : (
              action && <span className="-mr-2.5 ml-auto">{action}</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
