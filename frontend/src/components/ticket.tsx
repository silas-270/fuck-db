import * as React from "react";
import { ArrowRight } from "lucide-react";

import { hm } from "@/lib/format";
import { cn } from "@/lib/utils";
import { LineBadge } from "@/components/bits";

/** Fahrkarte: das eine Material für alles, was eine Verbindung, Fahrt oder Route ist. Besteht aus Teilen
    (cut-* in globals.css), zwischen denen die Perforation liegt. Mit onClick ist das ganze Ticket der Knopf. */
export function Ticket({
  className,
  onClick,
  children,
  ...props
}: React.ComponentProps<"button">) {
  const cls = cn(
    "on-ticket group flex w-full overflow-hidden rounded-2xl text-left",
    className,
  );
  if (!onClick) return <div className={cls}>{children}</div>;
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        cls,
        "outline-none transition hover:brightness-115 focus-visible:ring-[3px] focus-visible:ring-ring active:scale-[0.98]",
      )}
      {...props}
    >
      {children}
    </button>
  );
}

/** Abriss rechts: immer gleich breit, trägt nur die eine Zahl, auf die es ankommt */
export function Stub({
  className,
  children,
}: {
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "cut-l flex w-[4.75rem] shrink-0 flex-col items-center justify-center bg-tafel text-xl font-bold tabular-nums",
        className,
      )}
    >
      {children}
    </span>
  );
}

const COUNTS = 20; // ab so vielen Minuten am Ziel zählt die Fahrt (claim.py: MIN_CASE_MIN)

/** Verspätung auf dem Abriss: gelb, sobald sie zählt; Strich, solange sie niemand kennt */
export function Delay({ minutes }: { minutes: number | null }) {
  if (minutes === null)
    return (
      <span className="text-muted-foreground" title="Verspätung noch unbekannt">
        –
      </span>
    );
  const late = Math.max(0, minutes);
  return (
    <span
      className={late >= COUNTS ? "text-gelb" : "text-muted-foreground"}
      title={`${late} Minuten verspätet`}
    >
      +{late}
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

/** Eine Fahrt: Zeiten wie geplant mit der Strecke dazwischen, darunter die Züge, auf dem Abriss die Verspätung.
    Mit `strip` hängt unten noch ein Streifen zum Abreißen (dann ohne onClick). */
export function TripTicket({
  t,
  title,
  strip,
  onClick,
  disabled,
}: {
  t: Trip;
  title?: React.ReactNode;
  strip?: React.ReactNode;
  onClick?: () => void;
  disabled?: boolean;
}) {
  const body = (
    <>
      <span className="cut-r flex min-w-0 flex-1 flex-col gap-3 bg-tafel-hi px-4 py-3.5">
        {title && <span className="text-lg leading-tight font-semibold">{title}</span>}
        <span className="flex items-center gap-3 text-xl leading-none font-semibold tabular-nums">
          {hm(t.planned_dep)}
          <Track progress={t.progress} />
          {hm(t.planned_arr)}
        </span>
        <span className="flex flex-wrap gap-1">
          {t.trains.map((x, i) => (
            <TrainBadge key={i} {...x} />
          ))}
        </span>
      </span>
      <Stub>
        <Delay minutes={t.delay_min} />
      </Stub>
    </>
  );
  if (strip)
    return (
      <Ticket className="flex-col">
        <div className="cut-b flex">{body}</div>
        <div className="cut-t bg-tafel">{strip}</div>
      </Ticket>
    );
  return (
    <Ticket onClick={onClick} disabled={disabled}>
      {body}
    </Ticket>
  );
}

/** Strecke zwischen den Zeiten; der Punkt ist dort, wo man gerade ungefähr ist */
function Track({ progress }: { progress?: number }) {
  if (progress === undefined)
    return <span className="h-0.5 flex-1 rounded-full bg-foreground/25" />;
  const at = `${progress * 100}%`;
  return (
    <span className="relative h-2.5 flex-1">
      <span className="absolute inset-x-0 top-1 h-0.5 rounded-full bg-foreground/25" />
      <span
        className="absolute top-1 left-0 h-0.5 rounded-full bg-gelb"
        style={{ width: at }}
      />
      {/* um den eigenen Anteil zurück: bleibt an beiden Enden auf der Strecke */}
      <span
        className="absolute top-0 size-2.5 rounded-full bg-gelb"
        style={{ left: at, transform: `translateX(-${at})` }}
      />
    </span>
  );
}

export function TrainBadge({
  line,
  cancelled,
}: {
  line: string;
  cancelled: boolean;
}) {
  if (!cancelled) return <LineBadge name={line} />;
  return (
    <span className="inline-flex h-5 items-center rounded-[5px] bg-foreground/15 px-1.5 text-xs font-semibold text-muted-foreground line-through decoration-2">
      {line.replace(/\s+/g, "")}
      <span className="sr-only"> fällt aus</span>
    </span>
  );
}

/** Verbindung: oben das eine Ende, unten das andere */
export function ConnectionTicket({
  from,
  to,
  both,
  onClick,
}: {
  from: string;
  to: string;
  both: boolean;
  onClick: () => void;
}) {
  const half =
    "flex min-h-15 flex-1 items-center gap-3 px-5 py-3 text-[1.375rem] leading-tight font-semibold tracking-tight sm:min-h-16";
  return (
    <Ticket
      onClick={onClick}
      aria-label={`${from} ${both ? "und" : "nach"} ${to}`}
      className="h-full flex-col"
    >
      <span className={cn(half, "cut-b bg-tafel-hi")}>
        <span className="min-w-0 break-words">{from}</span>
      </span>
      <span className={cn(half, "cut-t bg-tafel")}>
        <span className="min-w-0 flex-1 break-words">{to}</span>
        {!both && (
          <ArrowRight className="size-5 shrink-0 text-gelb" aria-hidden />
        )}
      </span>
    </Ticket>
  );
}
