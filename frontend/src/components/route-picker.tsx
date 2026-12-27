"use client";

import * as React from "react";
import useSWR from "swr";
import { Loader2, Plus, X } from "lucide-react";

import type { Connections, Station } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { LineBadge } from "@/components/bits";
import { StationPicker } from "@/components/station-picker";

/** Wie im Backend (smart/suggest.py): Start, Ziel und höchstens 5 Umstiege */
const MAX_STOPS = 7;

/** Feld für einen Bahnhof; erstes = Start, letztes = Ziel. key bleibt beim Einfügen und Entfernen gleich. */
type Field = { key: number; station: Station | null };

type LegState = {
  loading: boolean;
  error?: Error;
  lines: string[];
  /** Richtungen ohne direkten Nahverkehrszug */
  missing: ("fwd" | "back")[];
  same: boolean;
};

/** Immer beide Richtungen holen: „Nur hin“ braucht dann keine neue Anfrage */
function useLeg(a: Station | undefined, b: Station | undefined, both: boolean) {
  const same = !!a && a.eva === b?.eva;
  const { data, error } = useSWR<Connections, Error>(
    a && b && !same
      ? `/api/connections?from_eva=${a.eva}&to_eva=${b.eva}&direction=both`
      : null,
    { revalidateOnFocus: false, revalidateIfStale: false },
  );
  if (!a || !b) return null;
  const wanted = both ? (["fwd", "back"] as const) : (["fwd"] as const);
  const leg: LegState = {
    loading: !same && !data && !error,
    error: data ? undefined : error,
    lines: [
      ...new Set(
        wanted.flatMap((k) => data?.[k]?.lines.map((g) => g.line_name) ?? []),
      ),
    ],
    missing: data ? wanted.filter((k) => !data[k]?.lines.length) : [],
    same,
  };
  return leg;
}

export function useRouteDraft(initial?: { stops: Station[]; both: boolean }) {
  const [fields, setFields] = React.useState<Field[]>(() =>
    (initial?.stops ?? [null, null]).map((station, key) => ({ key, station })),
  );
  const nextKey = React.useRef(MAX_STOPS);
  const [both, setBoth] = React.useState(initial?.both ?? true);

  // Verbindungen zwischen gewählten Bahnhöfen; ein noch leerer Umstieg dazwischen zählt nicht
  const stops = fields.flatMap((f) => f.station ?? []);
  const ends = !!fields[0].station && !!fields[fields.length - 1].station;
  const s = ends ? stops : [];
  // Hooks brauchen eine feste Anzahl: je möglichem Abschnitt einer
  const legs = [
    useLeg(s[0], s[1], both),
    useLeg(s[1], s[2], both),
    useLeg(s[2], s[3], both),
    useLeg(s[3], s[4], both),
    useLeg(s[4], s[5], both),
    useLeg(s[5], s[6], both),
  ].filter((l) => l !== null);

  const ready =
    ends &&
    stops.length === fields.length &&
    new Set(stops.map((x) => x.eva)).size === stops.length &&
    legs.every((l) => !l.loading && !l.error && !l.missing.length && !l.same);

  return {
    fields,
    legs,
    both,
    stops,
    ready,
    setBoth,
    set: (key: number, station: Station | null) =>
      setFields((fs) => fs.map((f) => (f.key === key ? { key, station } : f))),
    insert: (at: number, station: Station | null = null) => {
      const key = nextKey.current++;
      setFields((fs) => [...fs.slice(0, at), { key, station }, ...fs.slice(at)]);
    },
    remove: (key: number) =>
      setFields((fs) => fs.filter((f) => f.key !== key)),
  };
}

export type RouteDraft = ReturnType<typeof useRouteDraft>;

/** Route von oben nach unten wie ein Linienplan: Start, Umstiege, Ziel, dazwischen die Linien. Fährt irgendwo nichts
    direkt, steht dort von selbst das Feld für den Umstieg. */
export function RoutePicker({
  id = "route",
  draft,
  autoFocus,
}: {
  id?: string;
  draft: RouteDraft;
  autoFocus?: boolean;
}) {
  const { fields, legs, both } = draft;
  const full = fields.length >= MAX_STOPS;
  const last = fields.length - 1;
  const empty = fields.slice(1, -1).some((f) => !f.station);
  const rows: React.ReactNode[] = [];
  let asking = false; // ein Umstiegsfeld wird schon von selbst angeboten
  let chosen = -1; // wievielter gewählter Bahnhof

  fields.forEach((f, i) => {
    if (f.station) chosen++;
    rows.push(
      <Stop key={f.key} end={i === 0 || i === last}>
        <div className="min-w-0 flex-1">
          <StationPicker
            id={`${id}-${f.key}`}
            label={i === 0 ? "Von" : i === last ? "Nach" : "Umstieg in"}
            value={f.station}
            onChange={(st) => draft.set(f.key, st)}
            autoFocus={i === 0 ? autoFocus : i < last && !f.station}
          />
        </div>
        {/* auch an den Enden: ohne Nürnberg ist München das Ziel */}
        {fields.length > 2 && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="-mr-2 -ml-2 text-muted-foreground"
            title="Bahnhof entfernen"
            aria-label={`${f.station?.name ?? "Umstieg"} entfernen`}
            onClick={() => draft.remove(f.key)}
          >
            <X />
          </Button>
        )}
      </Stop>,
    );
    if (i === last) return;
    const leg = f.station ? legs[chosen] : undefined;
    const before = fields[i + 1].station; // sonst folgt schon ein leeres Umstiegsfeld
    const ask =
      !!leg?.missing.includes("fwd") && !!before && !full && !empty && !asking;
    rows.push(
      <Between
        key={`leg-${f.key}`}
        onInsert={full || empty || ask || asking ? undefined : () => draft.insert(i + 1)}
      >
        {leg && <LegInfo leg={leg} ask={ask || (!!leg.missing.length && !before)} />}
      </Between>,
    );
    if (ask) {
      asking = true;
      rows.push(
        <Stop key={`ask-${f.key}`}>
          <div className="min-w-0 flex-1">
            <StationPicker
              id={`${id}-ask`}
              label="Umstieg in"
              value={null}
              onChange={(st) => st && draft.insert(i + 1, st)}
              autoFocus
            />
          </div>
        </Stop>,
        <Between key={`ask-leg-${f.key}`} />,
      );
    }
  });

  return (
    <div className="grid gap-4">
      <div>{rows}</div>
      <ToggleGroup
        type="single"
        value={both ? "both" : "fwd"}
        onValueChange={(v) => v && draft.setBoth(v === "both")}
      >
        <ToggleGroupItem value="both">Hin und zurück</ToggleGroupItem>
        <ToggleGroupItem value="fwd">Nur hin</ToggleGroupItem>
      </ToggleGroup>
    </div>
  );
}

/** Bahnhof auf dem Linienplan (Punkt links), auch in der Eingabe je Zug */
export function Stop({ end, children }: { end?: boolean; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-3">
      <span
        aria-hidden
        className={cn(
          "size-3 shrink-0 rounded-full border-3 border-primary",
          end && "bg-primary",
        )}
      />
      {children}
    </div>
  );
}

/** Linie zwischen zwei Bahnhöfen; das + darauf fügt genau hier einen Umstieg ein */
function Between({
  onInsert,
  children,
}: {
  onInsert?: () => void;
  children?: React.ReactNode;
}) {
  return (
    <div className="flex gap-3">
      <span className="relative flex w-3 shrink-0 justify-center">
        <span aria-hidden className="-my-4 w-0.5 bg-primary/30" />
        {onInsert && (
          <button
            type="button"
            onClick={onInsert}
            title="Umstieg einfügen"
            aria-label="Umstieg einfügen"
            // Tippfläche größer als der Kreis (after)
            className="absolute top-1/2 left-1/2 flex size-5 -translate-1/2 items-center justify-center rounded-full border-2 border-primary bg-popover text-primary transition-colors outline-none after:absolute after:-inset-2.5 hover:bg-primary hover:text-primary-foreground focus-visible:focus-ring focus-visible:outline-offset-2"
          >
            <Plus className="size-3" strokeWidth={3.5} />
          </button>
        )}
      </span>
      <div className="flex min-h-9 min-w-0 flex-1 flex-wrap items-center gap-1 py-1.5 text-sm text-muted-foreground">
        {children}
      </div>
    </div>
  );
}

function LegInfo({ leg, ask }: { leg: LegState; ask: boolean }) {
  if (leg.same) return <>Jeder Bahnhof geht nur einmal</>;
  if (leg.error)
    return <span className="text-destructive">{leg.error.message}</span>;
  if (leg.loading)
    return (
      <>
        <Loader2 className="size-4 animate-spin" />
        <span className="sr-only">Suche direkte Züge</span>
      </>
    );
  if (leg.missing.includes("fwd"))
    return <>Kein direkter Zug.{ask && " Wo steigst du um?"}</>;
  return (
    <>
      {leg.lines.map((l) => (
        <LineBadge key={l} name={l} />
      ))}
      {leg.missing.includes("back") && (
        <span className="ml-1">Zurück kein direkter Zug</span>
      )}
    </>
  );
}
