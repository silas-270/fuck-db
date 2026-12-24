"use client";

import * as React from "react";
import useSWR from "swr";
import Link from "next/link";

import { ApiError } from "@/lib/api";
import { hm, shiftDay, today } from "@/lib/format";
import type { PastTrip, Routes, Station } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useStatus } from "@/components/app-shell";
import { LineBadge } from "@/components/bits";
import { ErrorNotice } from "@/components/board";
import { useCheckIn } from "@/components/checkins";
import { connections, shortName } from "@/components/connection-list";
import { DayStepper } from "@/components/day-stepper";
import { BackTitle, Loading } from "@/components/live-trips";
import { Button } from "@/components/ui/button";

const KEPT = 39; // so viele Tage zurück gibt es Zugdaten (config.py: purge_after)

/** Einchecken vergessen: Verbindung und Tag wählen, dann die Fahrt antippen */
export function TripSearch({ from, to }: { from: string; to: string }) {
  const { data: status } = useStatus();
  const now = status?.now.slice(0, 10) ?? today();
  const [picked, setPicked] = React.useState<string>();
  const [chosenDay, setDay] = React.useState<string>();
  const day = chosenDay ?? now;

  const { data, error, mutate } = useSWR<Routes>("/api/routes");
  const all = connections(data?.routes ?? []);
  const names = all.flatMap((c) => [c.from.name, c.to.name]);
  const key = (c: (typeof all)[number]) => `${c.from.eva}|${c.to.eva}`;
  const c = all.find((x) => key(x) === (picked ?? `${from}|${to}`)) ?? all[0];

  return (
    <section className="sm:pt-4">
      <BackTitle href="/">Welche Fahrt fehlt?</BackTitle>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <Loading />
      ) : (
        <div className="space-y-6">
          {c && (
            <>
              <div className="grid gap-3 lg:grid-cols-2 lg:gap-8">
                {all.length > 1 && (
                  <div className="flex flex-wrap gap-2">
                    {all.map((x) => (
                      <button
                        key={key(x)}
                        type="button"
                        aria-pressed={x === c}
                        onClick={() => setPicked(key(x))}
                        className={cn(
                          "min-h-12 rounded-xl px-4 text-left text-sm font-semibold outline-none transition-colors focus-visible:ring-[3px] focus-visible:ring-ring",
                          x === c
                            ? "bg-gelb text-gelb-foreground"
                            : "bg-card hover:bg-accent",
                        )}
                      >
                        {shortName(x.from.name, names)} –{" "}
                        {shortName(x.to.name, names)}
                      </button>
                    ))}
                  </div>
                )}
                <DayStepper
                  day={day}
                  min={shiftDay(now, -KEPT)}
                  max={now}
                  onChange={setDay}
                />
              </div>
              <div className="grid items-start gap-8 lg:grid-cols-2">
                <Direction
                  key={`hin${key(c)}${day}`}
                  from={c.from}
                  to={c.to}
                  day={day}
                  name={shortName(c.to.name, names)}
                />
                {c.both && (
                  <Direction
                    key={`her${key(c)}${day}`}
                    from={c.to}
                    to={c.from}
                    day={day}
                    name={shortName(c.from.name, names)}
                  />
                )}
              </div>
            </>
          )}
          <Button asChild variant="outline" className="w-full sm:w-auto">
            <Link
              href={
                c
                  ? `/eintragen/?from=${c.from.eva}&to=${c.to.eva}&day=${day}`
                  : "/eintragen/"
              }
            >
              Selbst eintragen
            </Link>
          </Button>
        </div>
      )}
    </section>
  );
}

function Direction({
  from,
  to,
  day,
  name,
}: {
  from: Station;
  to: Station;
  day: string;
  name: string;
}) {
  const { checkIn, busy } = useCheckIn();
  const [more, setMore] = React.useState(false);
  const { data, error, mutate } = useSWR<PastTrip[], Error>(
    `/api/past?from=${from.eva}&to=${to.eva}&day=${day}`,
  );
  const main = data?.filter((t) => !t.minor) ?? [];
  const rest = (data?.length ?? 0) - main.length;

  return (
    <div>
      <h2 className="mb-3 text-lg font-semibold">
        <span className="text-muted-foreground">nach</span> {name}
      </h2>
      {error instanceof ApiError && error.status === 409 ? (
        <p className="text-sm text-muted-foreground">{error.message}</p>
      ) : error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <Loading />
      ) : (
        <div className="space-y-2.5">
          {main.length === 0 && !more && (
            <p className="text-sm text-muted-foreground">
              Keine Verspätung ab 20 min
            </p>
          )}
          <ul className="space-y-2.5">
            {(more ? data : main).map((t) => (
              <li key={t.id} className="animate-flap">
                <PastRow t={t} disabled={busy} onClick={() => checkIn(t.id)} />
              </li>
            ))}
          </ul>
          {rest > 0 && !more && (
            <Button
              variant="ghost"
              className="w-full text-muted-foreground"
              onClick={() => setMore(true)}
            >
              Nicht dabei? {rest} weitere
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

/** Eine vergangene Verbindung: Zeiten wie geplant, Verspätung am Ziel, darunter die Züge */
function PastRow({
  t,
  disabled,
  onClick,
}: {
  t: PastTrip;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="flex w-full items-center gap-3 rounded-xl bg-tafel px-4 py-3 text-left text-tafel-foreground outline-none transition hover:bg-[oklch(from_var(--tafel)_calc(l+0.04)_calc(c+0.01)_h)] focus-visible:ring-[3px] focus-visible:ring-ring active:scale-[0.98] sm:px-5"
    >
      <span className="min-w-0 flex-1 space-y-2">
        <span className="block text-lg leading-tight font-semibold tabular-nums">
          {hm(t.planned_dep)} – {hm(t.planned_arr)}
        </span>
        <span className="flex flex-wrap gap-1">
          {t.trains.map((x, i) => (
            <LineBadge
              key={i}
              name={x.line}
              className={cn(x.cancelled && "line-through decoration-2 opacity-60")}
            />
          ))}
        </span>
      </span>
      {t.delay_min !== null && (
        <span className="text-xl font-bold text-gelb tabular-nums">
          +{t.delay_min}
        </span>
      )}
    </button>
  );
}
