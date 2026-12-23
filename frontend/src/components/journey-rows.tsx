import { ChevronRight } from "lucide-react";

import type { Correction, Journey, JourneyHint } from "@/lib/types";
import { BoardRow } from "@/components/board";
import { DelayTile, Route } from "@/components/bits";
import { Decide, DepartureCell } from "@/components/case-rows";
import { Legs } from "@/components/journey-legs";

const HINT: Record<JourneyHint, string> = {
  missed: "Anschluss verpasst?",
  waited: "Auf den verspäteten Zug gewartet?",
  later: "Späteren Anschluss geplant?",
  cancelled: "Ausgefallenen Zug eingeplant?",
  part: "Hier erst eingestiegen?",
  feeder: "Früheren Zug genommen?",
  single: "Nur diesen Zug gefahren?",
};

/** Eine Reise zum Prüfen: Start und Ziel, darunter die Züge der Reihe nach, rechts die Verspätung am Ziel */
export function JourneyRow({
  j,
  leaving = false,
  onDecide,
  edit,
}: {
  j: Journey;
  leaving?: boolean;
  onDecide: (a: "accept" | "reject") => void;
  /** Knopf zum Ändern der Züge */
  edit?: React.ReactNode;
}) {
  return (
    <Row j={j} leaving={leaving}>
      <Decide
        leaving={leaving}
        onDecide={onDecide}
        extra={edit}
        className="flex-row items-center justify-between sm:justify-between"
      >
        <DelayTile minutes={j.arr_delay_min} />
      </Decide>
    </Row>
  );
}

/** Eine Reise nur zum Ansehen, z. B. im Vorschlag der KI */
export function JourneyPreview({ j }: { j: Journey }) {
  return (
    <BoardRow>
      <DepartureCell dep={j.planned_dep} day={j.planned_dep.slice(0, 10)} />
      <div className="min-w-0 flex-1 space-y-1.5">
        <p className="text-pretty break-words">
          <Route from={j.from_name} to={j.to_name} />
        </p>
        <Legs legs={j.legs} dep={j.planned_dep} />
        {j.hint && (
          <p className="text-sm text-muted-foreground">{HINT[j.hint]}</p>
        )}
      </div>
      <DelayTile minutes={j.arr_delay_min} />
    </BoardRow>
  );
}

/** Früher einzeln bestätigte Züge und die ganze Reise dazu: alte Minuten, neue Minuten */
export function CorrectionRow({
  c,
  leaving = false,
  onDecide,
}: {
  c: Correction;
  leaving?: boolean;
  onDecide: (a: "accept" | "reject") => void;
}) {
  const before = c.replaces.reduce((n, r) => n + (r.arr_delay_min ?? 0), 0);
  return (
    <Row j={c.journey} leaving={leaving}>
      <Decide
        leaving={leaving}
        onDecide={onDecide}
        yes="Ganze Reise zählen"
        no="So lassen"
        className="flex-row items-center justify-between sm:justify-between"
      >
        <span className="flex items-center gap-2 tabular-nums">
          <span className="text-sm text-muted-foreground" title="bisher">
            +{before}
          </span>
          <ChevronRight className="size-3.5 text-muted-foreground" />
          <DelayTile minutes={Math.max(0, c.journey.arr_delay_min)} />
        </span>
      </Decide>
    </Row>
  );
}

function Row({
  j,
  leaving,
  children,
}: {
  j: Journey;
  leaving: boolean;
  children: React.ReactNode;
}) {
  return (
    <BoardRow leaving={leaving}>
      <DepartureCell dep={j.planned_dep} day={j.planned_dep.slice(0, 10)} />
      {/* Schmal (Handy, zwei Spalten): die Züge bekommen die ganze Breite, Verspätung und ✗/✓ kommen darunter */}
      <div className="@container min-w-0 flex-1">
        <div className="flex flex-col gap-2 @md:flex-row @md:items-center @md:gap-5">
          <div className="min-w-0 flex-1 space-y-1.5">
            <p className="text-pretty break-words">
              <Route from={j.from_name} to={j.to_name} />
            </p>
            <Legs legs={j.legs} dep={j.planned_dep} />
            {j.hint && (
              <p className="text-sm text-muted-foreground">{HINT[j.hint]}</p>
            )}
          </div>
          {children}
        </div>
      </div>
    </BoardRow>
  );
}
