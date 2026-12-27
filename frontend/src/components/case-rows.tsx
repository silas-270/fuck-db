import { Check, X } from "lucide-react";

import { hm, serviceDate } from "@/lib/format";
import type { DelayCase } from "@/lib/types";
import { cn } from "@/lib/utils";
import { LineBadge, Route } from "@/components/bits";
import { Legs } from "@/components/journey-legs";
import { shortName } from "@/components/connection-list";
import { Delay, Stub, Ticket } from "@/components/ticket";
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

/** Bestätigte Fahrt im Monat: ein Ticket, auf dem Abriss die Verspätung und darunter der Papierkorb */
export function MonthRow({
  c,
  children,
}: {
  c: DelayCase;
  children?: React.ReactNode;
}) {
  const ends = [c.from_name, c.to_name];
  return (
    <li className="animate-in duration-200 fade-in-0">
      <Ticket>
        <div className="cut-r min-w-0 flex-1 space-y-2 bg-tafel-hi px-4 py-3.5">
          <p className="text-sm leading-tight text-muted-foreground tabular-nums">
            {serviceDate(c.service_date)} · {hm(c.planned_dep)}
          </p>
          <p className="text-lg leading-tight text-pretty break-words">
            <Route
              from={shortName(c.from_name, ends)}
              to={shortName(c.to_name, ends)}
            />
          </p>
          {c.legs?.length ? (
            <Legs legs={c.legs} dep={c.planned_dep} />
          ) : (
            <div className="flex">
              <LineBadge name={c.line} />
            </div>
          )}
        </div>
        <Stub className="gap-1">
          <Delay minutes={c.arr_delay_min ?? 0} />
          {children}
        </Stub>
      </Ticket>
    </li>
  );
}
