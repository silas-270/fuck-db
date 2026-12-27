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
};

/** Eine Fahrt: Abfahrt, Strecke, Ankunft; darunter die Züge und, bei der Ankunft, die Verspätung */
export function TripLine({ t }: { t: Trip }) {
  return (
    <span className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-2.5 text-xl leading-none font-semibold tabular-nums">
      {hm(t.planned_dep)}
      <Track t={t} />
      {hm(t.planned_arr)}
      <span className="col-span-2 flex flex-wrap gap-1">
        {t.trains.map((x, i) => (
          <TrainBadge key={i} {...x} />
        ))}
      </span>
      <Delay minutes={t.delay_min} className="justify-self-end text-lg leading-5" />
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
        className="block w-full px-4 py-4 text-left outline-none transition-colors hover:bg-accent focus-visible:bg-accent active:bg-accent"
      >
        <TripLine t={t} />
      </button>
    </li>
  );
}

const trainColor = (x?: { line: string; cancelled: boolean }) =>
  !x || x.cancelled ? "var(--muted-foreground)" : lineColor(x.line);

/** Strecke in der Linienfarbe, wie auf dem Netzplan. Unterwegs: gefahren voll, der Rest blass, am Übergang
    der Zug. Vergangen: je Zug ein Stück. */
function Track({ t }: { t: Trip }) {
  if (t.progress === undefined)
    return (
      <span className="flex h-1 gap-0.5 overflow-hidden rounded-full">
        {t.trains.map((x, i) => (
          <span
            key={i}
            className="flex-1"
            style={{ backgroundColor: trainColor(x) }}
          />
        ))}
      </span>
    );
  const color = trainColor(t.trains.find((x) => !x.cancelled));
  const at = `${t.progress * 100}%`;
  return (
    <span className="relative h-3" style={{ color }}>
      <span className="absolute inset-x-0 top-1 h-1 rounded-full bg-foreground/12" />
      <span
        className="absolute top-1 left-0 h-1 rounded-full bg-current"
        style={{ width: at }}
      />
      {/* um den eigenen Anteil zurück: bleibt an beiden Enden auf der Strecke */}
      <span
        className="absolute top-0 size-3 rounded-full border-3 border-current bg-white"
        style={{ left: at, transform: `translateX(-${at})` }}
      />
    </span>
  );
}

function TrainBadge({ line, cancelled }: { line: string; cancelled: boolean }) {
  if (!cancelled) return <LineBadge name={line} />;
  return (
    <span className="inline-flex h-5 items-center rounded-[5px] bg-foreground/12 px-1.5 text-xs font-semibold text-muted-foreground line-through decoration-2">
      {line.replace(/\s+/g, "")}
      <span className="sr-only"> fällt aus</span>
    </span>
  );
}
