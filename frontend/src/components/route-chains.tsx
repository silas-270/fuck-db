"use client";

import { ArrowDown, Repeat } from "lucide-react";

import type { Chain, ChainLeg } from "@/lib/types";
import { hm, serviceDate } from "@/lib/format";
import { severity } from "@/lib/look";
import { cn } from "@/lib/utils";
import { BoardRow } from "@/components/board";
import { DelayTile, LineBadge } from "@/components/bits";

const STATUS: Record<Chain["status"], string | null> = {
  done: null,
  open: "unterwegs",
  uncertain: "Ankunft unsicher",
};

/** Smarter Modus: eine Zeile je Kette (Route mit allen Abschnitten). Noch ohne Entscheidung. */
export function ChainRow({ c }: { c: Chain }) {
  const status = STATUS[c.status];
  return (
    <BoardRow className="items-start">
      <div className="w-14 shrink-0 sm:w-20">
        <p className="text-lg leading-tight font-semibold tabular-nums">
          {hm(c.planned_dep)}
        </p>
        <p className="text-xs text-muted-foreground">
          {serviceDate(c.planned_dep.slice(0, 10))}
        </p>
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="text-pretty break-words font-semibold">
          {c.route.map((s, i) => (
            <span key={i}>
              {i > 0 && (
                <span className="font-normal text-muted-foreground"> → </span>
              )}
              <span
                className={cn(
                  !c.complete &&
                    !inChain(c, s) &&
                    "font-normal text-muted-foreground",
                )}
              >
                {s}
              </span>
            </span>
          ))}
        </p>
        {(status || !c.complete) && (
          <p className="text-xs text-muted-foreground">
            {[status, !c.complete && "Route nicht ganz abgedeckt"]
              .filter(Boolean)
              .join(" · ")}
          </p>
        )}
        <ol className="space-y-1.5">
          {c.legs.map((l) => (
            <LegLine key={l.run_id} l={l} />
          ))}
        </ol>
        <p className="text-xs text-muted-foreground">
          Ankunft {c.to_name}: Soll {hm(c.planned_arr)}, Ist {hm(c.actual_arr)}
        </p>
      </div>
      {c.delay_min != null && <DelayTile minutes={c.delay_min} />}
    </BoardRow>
  );
}

function inChain(c: Chain, station: string): boolean {
  return c.legs.some((l) => l.from_name === station || l.to_name === station);
}

function LegLine({ l }: { l: ChainLeg }) {
  const late = l.arr_delay_min ?? 0;
  return (
    <li
      className={cn(
        "flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm",
        !l.case_id && "text-muted-foreground",
      )}
    >
      {l.through ? (
        <Repeat className="size-3.5 shrink-0" aria-label="sitzen bleiben" />
      ) : (
        <ArrowDown className="size-3.5 shrink-0" aria-hidden />
      )}
      <span className="tabular-nums">
        {hm(l.planned_dep)}–{hm(l.planned_arr)}
      </span>
      <LineBadge name={l.line} className={cn(!l.case_id && "opacity-60")} />
      <span>
        {l.from_name} → {l.to_name}
      </span>
      {late > 0 && (
        <span
          className={cn(
            "rounded px-1 text-xs font-semibold tabular-nums",
            severity(late).cls,
          )}
        >
          +{late}
        </span>
      )}
      {l.cancelled && (
        <span className="text-xs font-semibold text-destructive">
          fällt aus
        </span>
      )}
      {l.planned_instead && (
        <span className="text-xs">geplant war {l.planned_instead}</span>
      )}
    </li>
  );
}
