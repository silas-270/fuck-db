"use client";

import * as React from "react";
import { useSWRConfig } from "swr";
import { FlaskConical, X } from "lucide-react";

import {
  getScenario,
  isMock,
  mockArrival,
  setScenario,
  type Scenario,
} from "@/lib/mock";
import { cn } from "@/lib/utils";

/** Nur im Mock-Modus: Zustände umschalten, die sich gegenseitig ausschließen */
export function MockPanel() {
  const [on, setOn] = React.useState(false);
  const [open, setOpen] = React.useState(false);
  const [sc, setSc] = React.useState<Scenario | null>(null);
  const { mutate } = useSWRConfig();

  React.useEffect(() => {
    // erst nach dem Hydrieren lesen: statischer Export rendert ohne localStorage vor
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setOn(isMock());
    setSc(getScenario());
  }, []);
  if (!on || !sc) return null;

  function update(patch: Partial<Scenario>) {
    const next = { ...sc!, ...patch };
    setScenario(next);
    setSc(next);
    mutate(() => true); // alles neu laden
  }

  if (!open)
    return (
      <button
        onClick={() => setOpen(true)}
        className="fixed bottom-20 left-4 sm:bottom-4 z-50 flex h-9 items-center gap-2 rounded-xl bg-popover px-3 text-sm font-medium shadow-lg"
      >
        <FlaskConical className="size-4 text-primary" /> Mock
      </button>
    );

  const toggle = (
    key: "leer" | "fehler" | "langsam" | "demo",
    label: string,
  ) => (
    <label className="flex cursor-pointer items-center justify-between gap-4 py-1">
      {label}
      <input
        type="checkbox"
        className="size-4 accent-primary"
        checked={sc[key]}
        onChange={(e) => update({ [key]: e.target.checked })}
      />
    </label>
  );

  return (
    <div className="fixed bottom-20 left-4 sm:bottom-4 z-50 w-64 max-w-[calc(100vw-2rem)] rounded-xl bg-popover p-4 text-sm shadow-xl">
      <div className="mb-2 flex items-center justify-between">
        <p className="flex items-center gap-2 font-semibold">
          <FlaskConical className="size-4 text-primary" /> Mock-Daten
        </p>
        <button
          onClick={() => setOpen(false)}
          className="rounded-md p-1 text-muted-foreground hover:bg-accent"
          aria-label="Zuklappen"
        >
          <X className="size-4" />
        </button>
      </div>
      <p className="mb-1 text-xs text-muted-foreground">Tracker</p>
      <div className="mb-3 grid grid-cols-3 gap-1 rounded-lg bg-field p-1">
        {(
          [
            ["aus", "Läuft"],
            ["tracker", "Steht"],
            ["schnittstelle", "API"],
          ] as const
        ).map(([v, l]) => (
          <button
            key={v}
            onClick={() => update({ stoerung: v })}
            className={cn(
              "h-7 rounded-md text-xs font-medium",
              sc.stoerung === v
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {l}
          </button>
        ))}
      </div>
      <p className="mb-1 text-xs text-muted-foreground">
        Fahrt ans Ziel bringen
      </p>
      <div className="mb-3 grid grid-cols-3 gap-1 rounded-lg bg-field p-1">
        {(
          [
            ["puenktlich", "+3"],
            ["verspaetet", "+24"],
            ["unklar", "Unklar"],
          ] as const
        ).map(([v, l]) => (
          <button
            key={v}
            onClick={() => {
              mockArrival(v);
              mutate(() => true);
            }}
            className="h-7 rounded-md text-xs font-medium text-muted-foreground hover:bg-accent hover:text-foreground"
          >
            {l}
          </button>
        ))}
      </div>
      {toggle("leer", "Alles leer")}
      {toggle("fehler", "Ladefehler")}
      {toggle("langsam", "Langsam laden (Skeletons)")}
      {toggle("demo", "Demo-Schild")}
      <a
        href="?mock=0"
        className="mt-3 block text-xs text-muted-foreground underline-offset-4 hover:underline"
      >
        Mock ausschalten
      </a>
    </div>
  );
}
