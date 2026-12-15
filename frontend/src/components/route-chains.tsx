import { ChevronRight } from "lucide-react";

import type { Chain, ChainLeg } from "@/lib/types";
import { hm } from "@/lib/format";
import { cn } from "@/lib/utils";
import { BoardRow } from "@/components/board";
import { DelayTile, LineBadge, RouteArrow } from "@/components/bits";
import { Decide, DepartureCell } from "@/components/case-rows";

const STATUS: Record<Chain["status"], string> = {
  done: "",
  open: "unterwegs",
  uncertain: "unklar",
};

/** Smarter Modus: eine Zeile je Kette. Oben die Route, darunter die Züge der Reihe nach, rechts die Verspätung
    am Ziel. Halte, die die Kette nicht abdeckt, sind blass. ✓/✗ gilt für alle verspäteten Züge der Kette, aber erst,
    wenn sie am Ziel ist: vorher könnte noch einer dazukommen. */
export function ChainRow({
  c,
  leaving = false,
  onDecide,
}: {
  c: Chain;
  leaving?: boolean;
  onDecide: (a: "accept" | "reject") => void;
}) {
  const result =
    c.delay_min != null ? (
      <DelayTile minutes={c.delay_min} />
    ) : (
      <span className="shrink-0 text-sm text-muted-foreground">
        {STATUS[c.status]}
      </span>
    );
  return (
    <BoardRow leaving={leaving}>
      <DepartureCell dep={c.planned_dep} day={c.planned_dep.slice(0, 10)} />
      <div className="min-w-0 flex-1 space-y-1.5">
        <p className="font-semibold text-pretty break-words">
          {c.route.map((s, i) => (
            <span key={i}>
              {i > 0 && (
                <>
                  {" "}
                  <RouteArrow />{" "}
                </>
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
        <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs">
          {c.legs.map((l, i) => (
            <Leg key={l.run_id} l={l} first={i === 0} />
          ))}
        </ol>
      </div>
      {c.status === "open" ? (
        result
      ) : (
        <Decide leaving={leaving} onDecide={onDecide}>
          {result}
        </Decide>
      )}
    </BoardRow>
  );
}

function inChain(c: Chain, station: string): boolean {
  return c.legs.some((l) => l.from_name === station || l.to_name === station);
}

/** Ein Zug: Linie, ab dem zweiten mit Abfahrt, dahinter nur, was schiefging */
function Leg({ l, first }: { l: ChainLeg; first: boolean }) {
  return (
    <li
      className="flex items-center gap-1.5"
      title={`${l.from_name} ${hm(l.planned_dep)} → ${l.to_name} ${hm(l.planned_arr)}`}
    >
      {!first && (
        <>
          <ChevronRight className="size-3.5 text-muted-foreground" />
          <span className="text-muted-foreground tabular-nums">
            {hm(l.planned_dep)}
          </span>
        </>
      )}
      <LineBadge name={l.line} className={cn(l.cancelled && "opacity-50")} />
      {l.cancelled && (
        <span className="font-semibold text-destructive">fällt aus</span>
      )}
      {l.planned_instead && (
        // "RE8 19102": die Zugnummer sagt niemandem etwas
        <span className="text-muted-foreground">
          statt {l.planned_instead.split(" ")[0]}
        </span>
      )}
    </li>
  );
}
