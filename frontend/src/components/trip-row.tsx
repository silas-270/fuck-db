import { hm } from "@/lib/format";
import { lineColor, severity } from "@/lib/look";
import { cn } from "@/lib/utils";
import { LineBadge } from "@/components/bits";

const COUNTS = 20; // ab so vielen Minuten am Ziel zählt die Fahrt (claim.py: MIN_CASE_MIN)

/** Verspätung als Zahl, in der Farbe ihrer Schwere, sobald sie zählt. Pünktlich oder unbekannt: nichts. */
export function Delay({
  minutes,
  className,
}: {
  minutes: number | null;
  className?: string;
}) {
  if (!minutes || minutes < 0) return null;
  return (
    <span
      className={cn(
        "font-bold tabular-nums",
        minutes >= COUNTS ? severity(minutes).text : "text-muted-foreground",
        className,
      )}
      title={`${minutes} Minuten verspätet`}
    >
      +{minutes}
    </span>
  );
}

type Trip = {
  planned_dep: string;
  planned_arr: string;
  trains: { line: string; cancelled: boolean }[];
  delay_min: number | null;
  /** wie weit die Fahrt ist, 0 bis 1; fehlt bei vergangenen */
  progress?: number;
  segments?: { line: string; cancelled: boolean; until: number }[];
};

/** Eine Fahrt, links und rechts gleich gebaut: Abfahrt, in der Mitte die Züge über ihrer Strecke, Ankunft mit
    der Verspätung darunter. `ends`: Bahnhöfe unter den Zeiten, wo sie sonst nirgends stehen. */
export function TripLine({ t, ends }: { t: Trip; ends?: [string, string] }) {
  return (
    <span className="block">
      <span className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3 text-xl leading-none font-semibold tabular-nums">
        {hm(t.planned_dep)}
        <span className="flex min-w-0 flex-col gap-1.5">
          {/* ab drei Zügen am Handy enger, damit sie in einer Zeile bleiben */}
          <span className={cn("flex flex-wrap justify-center gap-1", t.trains.length > 2 && "max-sm:gap-0.5")}>
            {t.trains.map((x, i) => (
              <TrainBadge
                key={i}
                {...x}
                className={t.trains.length > 2 ? "max-sm:px-1 max-sm:text-[0.625rem]" : undefined}
              />
            ))}
          </span>
          <Track t={t} />
        </span>
        <span className="flex flex-col items-end gap-1">
          {hm(t.planned_arr)}
          <Delay minutes={t.delay_min} className="text-base leading-none" />
        </span>
      </span>
      {ends && (
        <span className="mt-1.5 flex justify-between gap-4 text-sm text-muted-foreground">
          <span className="min-w-0 truncate">{ends[0]}</span>
          <span className="min-w-0 truncate">{ends[1]}</span>
        </span>
      )}
    </span>
  );
}

/** Dieselbe Fahrt als Zeile zum Antippen in einer Tafel */
export function TripRow({
  t,
  disabled,
  onClick,
}: {
  t: Trip;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        disabled={disabled}
        onClick={onClick}
        className="block w-full min-h-16 px-4 py-3 text-left outline-none transition-colors hover:bg-accent focus-visible:bg-accent active:bg-accent"
      >
        <TripLine t={t} />
      </button>
    </li>
  );
}

const trainColor = (x?: { line: string; cancelled: boolean }) =>
  !x || x.cancelled ? "var(--muted-foreground)" : lineColor(x.line);

/** Strecke wie auf dem Netzplan: je Zug ein Stück in seiner Linienfarbe, gefahren voll, der Rest blass.
    Bei vergangenen Fahrten sind die Stücke gleich lang. */
function Track({ t }: { t: Trip }) {
  const done = t.progress ?? 1;
  const parts =
    t.progress === undefined
      ? t.trains.map((x, i) => ({ ...x, until: (i + 1) / t.trains.length }))
      : (t.segments ?? [
          { ...(t.trains.find((x) => !x.cancelled) ?? { line: "", cancelled: true }), until: 1 },
        ]);
  return (
    <span className="flex h-1 gap-0.5 overflow-hidden rounded-full">
      {parts.map((x, i) => {
        const from = i ? parts[i - 1].until : 0;
        const length = x.until - from;
        if (length <= 0) return null;
        const color = trainColor(x);
        return (
          <span
            key={i}
            className="relative min-w-0"
            style={{ flex: `${length} 1 0%` }}
          >
            <span className="absolute inset-0 opacity-30" style={{ backgroundColor: color }} />
            <span
              className="absolute inset-y-0 left-0"
              style={{
                width: `${Math.min(1, Math.max(0, (done - from) / length)) * 100}%`,
                backgroundColor: color,
              }}
            />
          </span>
        );
      })}
    </span>
  );
}

function TrainBadge({
  line,
  cancelled,
  className,
}: {
  line: string;
  cancelled: boolean;
  className?: string;
}) {
  if (!cancelled) return <LineBadge name={line} className={className} />;
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded-[5px] bg-foreground/12 px-1.5 text-xs font-semibold text-muted-foreground line-through decoration-2",
        className,
      )}
    >
      {line.replace(/\s+/g, "")}
      <span className="sr-only"> fällt aus</span>
    </span>
  );
}
