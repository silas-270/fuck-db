import { Check, X } from "lucide-react";

import { hm, serviceDate } from "@/lib/format";
import type { DelayCase } from "@/lib/types";
import { cn } from "@/lib/utils";
import { BoardRow } from "@/components/board";
import { DelayTile, LineBadge, Route } from "@/components/bits";
import { Legs } from "@/components/journey-legs";
import { Button } from "@/components/ui/button";

/** Linke Spalte: Abfahrt groß, Tag darunter */
export function DepartureCell({
  dep,
  day,
}: {
  dep: string | null;
  day: string;
}) {
  return (
    <div className="w-14 shrink-0 sm:w-20">
      <p className="text-lg leading-tight font-semibold tabular-nums">
        {hm(dep)}
      </p>
      <p className="text-xs whitespace-nowrap text-muted-foreground">
        {serviceDate(day)}
      </p>
    </div>
  );
}

/** Rechte Spalte der Prüfliste: Verspätung, dazu ✗ und ✓. Beide Antworten sind gleich gut, darum ist keine gelb. */
export function Decide({
  children,
  leaving,
  onDecide,
  extra,
  yes = "Mitgefahren",
  no = "Nicht mitgefahren",
  className,
}: {
  children: React.ReactNode;
  leaving: boolean;
  /** weiterer Knopf vor ✗ und ✓ */
  extra?: React.ReactNode;
  yes?: string;
  no?: string;
  className?: string;
  onDecide: (a: "accept" | "reject") => void;
}) {
  return (
    <div
      className={cn(
        "flex shrink-0 flex-col items-end gap-1.5 sm:flex-row sm:items-center sm:gap-5",
        className,
      )}
    >
      {children}
        <div className="flex gap-1.5 sm:gap-2">
          {extra}
          <Button
            variant="secondary"
            size="icon-row"
            className="text-muted-foreground hover:text-destructive"
            onClick={() => onDecide("reject")}
            disabled={leaving}
            title={no}
            aria-label={no}
          >
            <X />
          </Button>
          <Button
            variant="secondary"
            size="icon-row"
            className="text-success"
            onClick={() => onDecide("accept")}
            disabled={leaving}
            title={yes}
            aria-label={yes}
          >
            <Check strokeWidth={3} />
          </Button>
        </div>
    </div>
  );
}

/** Bestätigte Fahrt im Monat, rechts außen Platz für den Papierkorb */
export function MonthRow({
  c,
  children,
}: {
  c: DelayCase;
  children?: React.ReactNode;
}) {
  return (
    <BoardRow>
      <DepartureCell dep={c.planned_dep} day={c.service_date} />
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-pretty break-words">
          <Route from={c.from_name} to={c.to_name} />
        </p>
        {c.legs?.length ? (
          <Legs legs={c.legs} dep={c.planned_dep} />
        ) : (
          <div className="flex">
            <LineBadge name={c.line} />
          </div>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-1 sm:gap-3">
        <DelayTile minutes={c.arr_delay_min ?? 0} />
        {children}
      </div>
    </BoardRow>
  );
}
