import { ChevronRight } from "lucide-react";

import type { Chain, ChainLeg } from "@/lib/types";
import { hm } from "@/lib/format";
import { severity } from "@/lib/look";
import { cn } from "@/lib/utils";
import { BoardRow } from "@/components/board";
import { DelayTile, LineBadge, Route } from "@/components/bits";
import { Decide, DepartureCell } from "@/components/case-rows";

/** Smarter Modus: eine Zeile je Abfahrt, nur Start und Ziel, darunter die Züge der Reihe nach. Gibt es ab demselben Zug
    mehrere Anschlüsse (`chains`, siehe groupRoutes), steht jeder mit eigenem ✓/✗ darunter. Rechts die Verspätung am
    Ziel, am Zug die, die ✓ übernimmt. Entscheiden geht erst am Ziel: vorher könnte noch ein Zug dazukommen. */
export function ChainRow({
  chains,
  leaving,
  onDecide,
}: {
  chains: Chain[];
  leaving?: Set<number | string>;
  onDecide: (c: Chain, a: "accept" | "reject") => void;
}) {
  const [first] = chains;
  const gone = (c: Chain) => leaving?.has(c.id) ?? false;
  const title = (
    <p className="text-pretty break-words">
      <Route from={first.from_name} to={first.to_name} />
    </p>
  );
  const decide = (c: Chain) => (
    <Decide
      leaving={gone(c)}
      onDecide={(a) => onDecide(c, a)}
      pending={c.status === "open" ? "unterwegs" : undefined}
      className="flex-row items-center justify-between sm:justify-between"
    >
      {c.delay_min != null ? (
        <DelayTile minutes={c.delay_min} />
      ) : (
        <span className="min-w-14 text-center text-sm text-muted-foreground">
          {c.status === "uncertain" && "unklar"}
        </span>
      )}
    </Decide>
  );
  const single = chains.length === 1;
  // Schmal (Handy, zwei Spalten): die Züge bekommen die ganze Breite, Verspätung und ✗/✓ kommen darunter
  const line = "flex flex-col gap-2 @md:flex-row @md:items-center @md:gap-5";
  return (
    <BoardRow
      leaving={chains.every(gone)}
      className={cn(!single && "items-start")}
    >
      <DepartureCell
        dep={first.planned_dep}
        day={first.planned_dep.slice(0, 10)}
      />
      <div className="@container min-w-0 flex-1">
        {single ? (
          <div className={line}>
            <div className="min-w-0 flex-1 space-y-1.5">
              {title}
              <Legs c={first} />
            </div>
            {decide(first)}
          </div>
        ) : (
          <>
            {title}
            <ul className="divide-y divide-rule">
              {chains.map((c) => (
                <li
                  key={c.id}
                  className={cn(
                    line,
                    "py-2.5 transition-opacity last:pb-0",
                    gone(c) && "opacity-0",
                  )}
                >
                  <div className="min-w-0 flex-1">
                    <Legs c={c} />
                  </div>
                  {decide(c)}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </BoardRow>
  );
}

function Legs({ c }: { c: Chain }) {
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-1.5 text-xs @md:gap-x-1.5">
      {c.legs.map((l, i) => (
        <Leg key={l.run_id} l={l} first={i === 0} next={c.legs[i + 1]} />
      ))}
    </ol>
  );
}

/** Ein Zug: ab dem zweiten mit Abfahrt, Linie, dahinter die Minuten, die ✓ übernimmt, und was schiefging.
    Der Pfeil hängt hinten, damit eine umgebrochene Zeile mit der Uhrzeit beginnt. */
function Leg({
  l,
  first,
  next,
}: {
  l: ChainLeg;
  first: boolean;
  next?: ChainLeg;
}) {
  // ein einzelner Zug: seine Minuten stehen schon rechts
  const only = first && !next;
  // bleibt man im selben Zug sitzen, zählt er nur einmal: mit der Ankunft am letzten Ausstieg
  const counts = l.case_id != null && !(next?.through && next.case_id != null);
  return (
    <li
      className="flex items-center gap-1 whitespace-nowrap @md:gap-1.5"
      title={`${l.from_name} ${hm(l.planned_dep)} → ${l.to_name} ${hm(l.planned_arr)}`}
    >
      {!first && (
        <span className="text-muted-foreground tabular-nums">
          {hm(l.planned_dep)}
        </span>
      )}
      <LineBadge name={l.line} className={cn(l.cancelled && "opacity-50")} />
      {counts && !only && l.arr_delay_min != null && (
        <span
          className={cn(
            "font-bold tabular-nums",
            severity(l.arr_delay_min).text,
          )}
        >
          +{l.arr_delay_min}
        </span>
      )}
      {l.cancelled && (
        <span className="font-semibold text-destructive">fällt aus</span>
      )}
      {l.planned_instead && (
        // "RE8 19102": die Zugnummer sagt niemandem etwas
        <span className="text-muted-foreground">
          statt {l.planned_instead.split(" ")[0]}
        </span>
      )}
      {next && <ChevronRight className="size-3.5 text-muted-foreground" />}
    </li>
  );
}
