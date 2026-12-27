"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { Plus, X } from "lucide-react";

import { api } from "@/lib/api";
import { complete, COUNTS, totalDelay, type Step } from "@/lib/entry";
import { hm, shiftDay, today } from "@/lib/format";
import type { Checkin, Routes, Station } from "@/lib/types";
import { cn } from "@/lib/utils";
import { SubTitle, useStatus } from "@/components/app-shell";
import { FormError } from "@/components/banner";
import { DelayTile } from "@/components/bits";
import { DayStepper } from "@/components/day-stepper";
import { Loading } from "@/components/live-trips";
import { Stop } from "@/components/route-picker";
import { StationPicker } from "@/components/station-picker";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

/** Ohne Uhr- und Pfeilsymbol des Browsers: Die nehmen am Handy den Platz für den Inhalt */
const PLAIN = "[&::-webkit-calendar-picker-indicator]:hidden!";

type Start = {
  day: string;
  from: Station | null;
  to: Station | null;
  dep: string;
  /** ursprünglich geplante Ankunft */
  planned: string;
};

/** Lädt, was schon bekannt ist, und öffnet damit das Formular */
export function TripEntry({
  checkin,
  from,
  to,
  day,
}: {
  checkin: number | null;
  from: string | null;
  to: string | null;
  day: string | null;
}) {
  const { data: status } = useStatus();
  const now = status?.now.slice(0, 10) ?? today();
  const { data: routes, error } = useSWR<Routes>("/api/routes");
  const { data: checkins } = useSWR<Checkin[]>(checkin ? "/api/checkins" : null);
  const ready = (routes || error) && (!checkin || checkins);

  const c = checkins?.find((x) => x.id === checkin);
  const stations = routes?.routes.flatMap((r) => r.stops) ?? [];
  const station = (eva: string | null) =>
    stations.find((s) => s.eva === eva) ?? null;
  const start: Start = c
    ? {
        day: c.trip.planned_dep.slice(0, 10),
        from: c.from,
        to: c.to,
        dep: hm(c.trip.planned_dep),
        planned: hm(c.trip.planned_arr),
      }
    : {
        day: day && day <= now ? day : now,
        from: station(from),
        to: station(to),
        dep: "",
        planned: "",
      };
  const lines = routes?.routes.flatMap((r) => r.lines.flat()) ?? [];

  return (
    <section className="mx-auto max-w-xl sm:pt-4">
      <SubTitle href="/">Fahrt eintragen</SubTitle>
      {ready ? (
        <EntryForm
          start={start}
          now={now}
          checkin={c?.id ?? null}
          lines={[...new Set(lines.map((l) => l.replace(/\s+/g, "")))].sort()}
        />
      ) : (
        <Loading />
      )}
    </section>
  );
}

function EntryForm({
  start,
  now,
  checkin,
  lines,
}: {
  start: Start;
  now: string;
  checkin: number | null;
  lines: string[];
}) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const nextId = React.useRef(1);
  const [day, setDay] = React.useState(start.day);
  const [from, setFrom] = React.useState(start.from);
  const [steps, setSteps] = React.useState<Step[]>([
    { id: 0, line: "", dep: start.dep, to: start.to, arr: "", delay: "" },
  ]);
  const [planned, setPlanned] = React.useState(start.planned);
  const [differs, setDiffers] = React.useState(!!start.planned);
  const [busy, setBusy] = React.useState(false);
  const [problem, setProblem] = React.useState<string>();

  const set = (id: number, change: Partial<Step>) => {
    setProblem(undefined);
    setSteps((old) => old.map((s) => (s.id === id ? { ...s, ...change } : s)));
  };
  /** Noch ein Zug. Das vorgegebene Ziel wandert mit: Dazwischen kommt ja der Umstieg. */
  function add() {
    const last = steps[steps.length - 1];
    const moves = !!start.to && last.to?.eva === start.to.eva && !last.arr;
    const id = nextId.current;
    nextId.current += 2;
    setSteps([
      ...steps.slice(0, -1),
      // neue id: Das Feld fängt leer an, statt den alten Namen als Suchtext zu behalten
      moves ? { ...last, id, to: null } : last,
      {
        id: id + 1,
        line: "",
        dep: "",
        to: moves ? start.to : null,
        arr: "",
        delay: "",
      },
    ]);
  }

  const late = totalDelay(steps, differs ? planned : "");
  const ok = complete(from, steps) && (!differs || !!planned);
  const goal = steps[steps.length - 1].to;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!ok || !from) return;
    setBusy(true);
    setProblem(undefined);
    try {
      const r = await api<{ delay_min: number; month: string }>("/api/manual", {
        method: "POST",
        body: JSON.stringify({
          day,
          start: from.eva,
          steps: steps.map((s) => ({
            line: s.line.trim(),
            dep: s.dep,
            to: s.to!.eva,
            arr: s.arr,
            delay_min: s.delay === "" ? null : Number(s.delay),
          })),
          planned_arr: differs ? planned : null,
          checkin,
        }),
      });
      await mutate(
        (k) =>
          typeof k === "string" &&
          /^\/api\/(checkins|delays|claim|status|past)/.test(k),
      );
      toast.success(`+${r.delay_min} eingetragen`);
      router.push(`/monat/?month=${r.month}`);
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-4">
      <DayStepper
        day={day}
        min={shiftDay(now, -365)}
        max={now}
        onChange={setDay}
      />
      <datalist id="entry-lines">
        {lines.map((l) => (
          <option key={l} value={l} />
        ))}
      </datalist>

      <div className="pt-1">
        <Stop end>
          <div className="min-w-0 flex-1">
            <StationPicker
              id="entry-from"
              label="Von"
              value={from}
              onChange={setFrom}
            />
          </div>
        </Stop>
        {steps.map((s, i) => (
          <StepFields
            key={s.id}
            s={s}
            n={i + 1}
            last={i === steps.length - 1}
            onChange={(change) => set(s.id, change)}
            onRemove={
              steps.length > 1
                ? () => setSteps((old) => old.filter((x) => x.id !== s.id))
                : undefined
            }
          />
        ))}
        <Button
          type="button"
          variant="secondary"
          className="ml-6"
          onClick={add}
          disabled={steps.length >= 10}
        >
          <Plus /> Umstieg
        </Button>
      </div>

      {differs ? (
        <div className="flex animate-flap items-center gap-3">
          <Label htmlFor="entry-planned" className="min-w-0 flex-1 leading-snug">
            Geplante Ankunft{goal && ` in ${goal.name}`}
          </Label>
          <Input
            id="entry-planned"
            type="time"
            className={cn("w-28 shrink-0 tabular-nums dark:scheme-dark", PLAIN)}
            value={planned}
            onChange={(e) => setPlanned(e.target.value)}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="-mx-2 text-muted-foreground"
            aria-label="Doch wie geplant gefahren"
            onClick={() => setDiffers(false)}
          >
            <X />
          </Button>
        </div>
      ) : (
        <Button
          type="button"
          variant="secondary"
          className="w-full px-3 text-sm sm:w-auto"
          onClick={() => setDiffers(true)}
        >
          Anschluss verpasst oder Zug ausgefallen?
        </Button>
      )}

      {problem && <FormError>{problem}</FormError>}
      <div className="flex flex-col gap-3 pt-2 sm:flex-row sm:items-center sm:justify-between">
        <span className="flex items-center gap-3 text-sm empty:hidden">
          {late !== null && <DelayTile minutes={late} />}
          {late !== null && late < COUNTS && (
            <span className="text-muted-foreground">
              zählt erst ab {COUNTS} min
            </span>
          )}
        </span>
        <Button
          type="submit"
          size="lg"
          busy={busy}
          disabled={!ok || late === null || late < COUNTS}
        >
          Eintragen
        </Button>
      </div>
    </form>
  );
}

/** Ein Zug: Linie und Ausstieg, darunter Abfahrt, Ankunft (laut Fahrplan) und Verspätung */
function StepFields({
  s,
  n,
  last,
  onChange,
  onRemove,
}: {
  s: Step;
  n: number;
  last: boolean;
  onChange: (change: Partial<Step>) => void;
  onRemove?: () => void;
}) {
  const id = (field: string) => `entry-${s.id}-${field}`;
  return (
    <fieldset className="relative min-w-0 animate-flap">
      <legend className="sr-only">Zug {n}</legend>
      <Ride>
        <div className="grid grid-cols-2 gap-3">
          <Field id={id("line")} label="Linie">
            <Input
              id={id("line")}
              list="entry-lines"
              className={PLAIN}
              maxLength={20}
              autoComplete="off"
              autoCapitalize="characters"
              placeholder="RE9"
              value={s.line}
              onChange={(e) => onChange({ line: e.target.value })}
            />
          </Field>
          <Field id={id("dep")} label="Ab">
            <Time id={id("dep")} value={s.dep} onChange={(dep) => onChange({ dep })} />
          </Field>
        </div>
      </Ride>
      <Stop end={last}>
        <div className="min-w-0 flex-1">
          <StationPicker
            id={id("to")}
            label={last ? "Nach" : "Umstieg in"}
            value={s.to}
            onChange={(to) => onChange({ to })}
          />
        </div>
        {onRemove && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="-mr-2 -ml-2 text-muted-foreground"
            aria-label={`Zug ${n} entfernen`}
            onClick={onRemove}
          >
            <X />
          </Button>
        )}
      </Stop>
      <Ride plain={last}>
        <div className="grid grid-cols-2 gap-3">
          <Field id={id("arr")} label="An">
            <Time id={id("arr")} value={s.arr} onChange={(arr) => onChange({ arr })} />
          </Field>
          <Field id={id("delay")} label="Verspätung">
            <div className="relative">
              <Input
                id={id("delay")}
                inputMode="numeric"
                autoComplete="off"
                maxLength={4}
                className="pr-12 tabular-nums"
                value={s.delay}
                onChange={(e) =>
                  onChange({ delay: e.target.value.replace(/\D/g, "") })
                }
              />
              <span className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2 text-sm text-muted-foreground">
                min
              </span>
            </div>
          </Field>
        </div>
      </Ride>
    </fieldset>
  );
}

/** Felder zwischen zwei Bahnhöfen, links läuft die Strecke weiter; `plain`: nach dem Ziel ohne sie */
function Ride({ plain, children }: { plain?: boolean; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <span aria-hidden className="flex w-3 shrink-0 justify-center">
        {!plain && <span className="-my-4 w-0.5 bg-primary/30" />}
      </span>
      <div className="min-w-0 flex-1 pt-2.5 pb-3.5">{children}</div>
    </div>
  );
}

function Field({
  id,
  label,
  children,
}: {
  id: string;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="min-w-0 space-y-1.5">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

function Time({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <Input
      id={id}
      type="time"
      className={cn("tabular-nums dark:scheme-dark", PLAIN)}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
