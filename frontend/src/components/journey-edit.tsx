"use client";

import * as React from "react";
import useSWR from "swr";
import { Pencil } from "lucide-react";

import { api } from "@/lib/api";
import { hm } from "@/lib/format";
import type { Journey, JourneyEdit, TrainOption } from "@/lib/types";
import { DelayTile, Route } from "@/components/bits";
import { FormError } from "@/components/banner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";

const MIN = 20; // darunter kein Fall (backend/src/tracker/claim.py)

/** Gewählte Züge je Abschnitt; null = so, wie der Server rechnet */
type Choice = (number | null)[];
export type JourneyChoice = {
  id: string;
  planned?: Choice;
  actual?: Choice;
  end?: number | null;
  start?: number;
};

/** Andere Verbindung geplant, anderer Zug genommen oder früher ausgestiegen */
export function EditJourney({
  j,
  disabled,
  onAccept,
}: {
  j: Journey;
  disabled?: boolean;
  onAccept: (choice: JourneyChoice) => void;
}) {
  const [open, setOpen] = React.useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button
          variant="ghost"
          size="icon-row"
          className="text-muted-foreground"
          disabled={disabled}
          title="Züge ändern"
          aria-label="Züge ändern"
        >
          <Pencil />
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <EditForm
          j={j}
          onAccept={(choice) => {
            setOpen(false);
            onAccept(choice);
          }}
        />
      </DialogContent>
    </Dialog>
  );
}

function EditForm({
  j,
  onAccept,
}: {
  j: Journey;
  onAccept: (choice: JourneyChoice) => void;
}) {
  const id = j.id;
  const [planned, setPlanned] = React.useState<Choice>(j.choice.planned);
  const [actual, setActual] = React.useState<Choice>(j.choice.actual);
  const [end, setEnd] = React.useState<number | null>(j.choice.end);
  const [start, setStart] = React.useState(0);
  const body = JSON.stringify({ id, planned, actual, end, start });
  const {
    data: e,
    error,
    isLoading,
  } = useSWR<JourneyEdit, Error>(
    ["/api/review/edit", body],
    () => api<JourneyEdit>("/api/review/edit", { method: "POST", body }),
    { keepPreviousData: true, revalidateOnFocus: false },
  );

  /** Ein neuer Zug macht die Wahl der folgenden hinfällig */
  const pick = (old: Choice, i: number, run: number): Choice => [
    ...Array.from({ length: i }, (_, k) => old[k] ?? null),
    run,
  ];
  /** Anderer Einstieg: Abschnitte zählen ab dort, die alte Wahl passt nicht mehr */
  function board(at: number) {
    setStart(at);
    setPlanned(at ? [] : j.choice.planned);
    setActual(at ? [] : j.choice.actual);
    setEnd(at ? null : j.choice.end);
  }
  const late = e?.journey.arr_delay_min ?? 0;

  return (
    <>
      <DialogHeader>
        <DialogTitle>Züge ändern</DialogTitle>
        <DialogDescription>
          Es zählt die Ankunft am Ziel gegenüber der geplanten Verbindung.
        </DialogDescription>
      </DialogHeader>
      {error ? (
        <FormError>{error.message}</FormError>
      ) : !e ? (
        <Skeleton className="h-48 w-full" />
      ) : (
        <>
          <div className="min-w-0 space-y-5">
            {e.starts.length > 1 && (
              <div className="space-y-1.5">
                <Label htmlFor="journey-start">Eingestiegen in</Label>
                <Select id="journey-start" value={e.start} onChange={(ev) => board(Number(ev.target.value))}>
                  {e.starts.map((x) => (
                    <option key={x.start} value={x.start}>
                      {x.name}
                    </option>
                  ))}
                </Select>
              </div>
            )}
            {e.legs.map((l, i) => (
              <fieldset key={i} className="min-w-0 space-y-2">
                <legend className="text-sm">
                  <Route from={l.from_name} to={l.to_name} />
                </legend>
                <div className="grid grid-cols-2 gap-3">
                  <Trains
                    id={`planned-${i}`}
                    label="Geplant"
                    options={l.planned}
                    value={e.planned[i]}
                    onChange={(run) => setPlanned(pick(planned, i, run))}
                  />
                  <Trains
                    id={`actual-${i}`}
                    label="Genommen"
                    options={l.actual}
                    value={e.actual[i]}
                    onChange={(run) => setActual(pick(actual, i, run))}
                  />
                </div>
              </fieldset>
            ))}
            {e.ends.length > 1 && (
              <div className="space-y-1.5">
                <Label htmlFor="journey-end">Ausgestiegen in</Label>
                <Select
                  id="journey-end"
                  value={e.end}
                  onChange={(ev) => setEnd(Number(ev.target.value))}
                >
                  {e.ends.map((x) => (
                    <option key={x.end} value={x.end}>
                      {x.name}
                    </option>
                  ))}
                </Select>
              </div>
            )}
          </div>
          <DialogFooter className="flex-row items-center justify-between sm:justify-between">
            <span className="flex items-center gap-3 text-sm">
              <DelayTile minutes={Math.max(0, late)} />
              {late < MIN && (
                <span className="text-muted-foreground">
                  zählt erst ab {MIN} min
                </span>
              )}
            </span>
            <Button
              disabled={late < MIN || isLoading}
              onClick={() =>
                onAccept({
                  id,
                  planned: e.planned,
                  actual: e.actual,
                  end: e.end,
                  start: e.start,
                })
              }
            >
              Mitgefahren
            </Button>
          </DialogFooter>
        </>
      )}
    </>
  );
}

function Trains({
  id,
  label,
  options,
  value,
  onChange,
}: {
  id: string;
  label: string;
  options: TrainOption[];
  value: number | undefined;
  onChange: (run: number) => void;
}) {
  return (
    <div className="min-w-0 space-y-1.5">
      <Label htmlFor={id} className="text-muted-foreground">
        {label}
      </Label>
      <Select
        id={id}
        className="pr-7 pl-2.5 sm:text-sm"
        value={value ?? ""}
        onChange={(ev) => onChange(Number(ev.target.value))}
      >
        {options.map((o) => (
          <option key={o.run_id} value={o.run_id}>
            {hm(o.planned_dep)} {o.line.replace(/\s+/g, "")}
            {o.arr_delay_min ? ` +${o.arr_delay_min}` : ""}
          </option>
        ))}
      </Select>
    </div>
  );
}
