import { ChevronRight } from "lucide-react";

import type { JourneyLeg } from "@/lib/types";
import { hm } from "@/lib/format";
import { LineBadge } from "@/components/bits";

/** Züge der Reihe nach, ab dem zweiten mit Abfahrt; der erste nur, wenn es nicht der geplante (`dep`) war. Der Pfeil hängt hinten, damit eine umgebrochene Zeile mit
    der Uhrzeit beginnt. */
export function Legs({
  legs,
  dep,
}: {
  legs: JourneyLeg[];
  dep: string | null;
}) {
  // im selben Zug sitzen geblieben: ein Zug
  const trains = legs.filter((l) => !l.through);
  return (
    <ol className="flex flex-wrap items-center gap-x-1 gap-y-1.5 text-xs @md:gap-x-1.5">
      {trains.map((l, i) => (
        <li
          key={l.run_id}
          className="flex items-center gap-1 whitespace-nowrap @md:gap-1.5"
        >
          {(i > 0 || hm(l.planned_dep) !== hm(dep)) && (
            <span className="text-muted-foreground tabular-nums">
              {hm(l.planned_dep)}
            </span>
          )}
          <LineBadge name={l.line} />
          {i < trains.length - 1 && (
            <ChevronRight className="size-3.5 text-muted-foreground" />
          )}
        </li>
      ))}
    </ol>
  );
}
