"use client";

import * as React from "react";
import useSWR from "swr";
import Link from "next/link";

import { ApiError } from "@/lib/api";
import { shiftDay, today } from "@/lib/format";
import type { PastTrip, Routes, Station } from "@/lib/types";
import { SubTitle, useStatus } from "@/components/app-shell";
import { ErrorNotice } from "@/components/board";
import { useCheckIn } from "@/components/checkins";
import { connections, shortName } from "@/components/connection-list";
import { DayStepper } from "@/components/day-stepper";
import { Loading } from "@/components/live-trips";
import { TripRow } from "@/components/trip-row";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";

const KEPT = 39; // so viele Tage zurück gibt es Zugdaten (config.py: purge_after)

/** Folgt `value`, sobald es kurz stillsteht: Beim Blättern über mehrere Tage zählt nur der letzte. */
function useSettled(value: string) {
  const [settled, setSettled] = React.useState(value);
  React.useEffect(() => {
    const t = setTimeout(() => setSettled(value), 300);
    return () => clearTimeout(t);
  }, [value]);
  return settled;
}

/** Einchecken vergessen: Verbindung und Tag wählen, dann die Fahrt antippen */
export function TripSearch({ from, to }: { from: string; to: string }) {
  const { data: status } = useStatus();
  const now = status?.now.slice(0, 10) ?? today();
  const [picked, setPicked] = React.useState<string>();
  const [chosenDay, setDay] = React.useState<string>();
  const day = chosenDay ?? now;
  const ready = useSettled(day) === day;

  const { data, error, mutate } = useSWR<Routes>("/api/routes");
  const all = connections(data?.routes ?? []);
  const names = all.flatMap((c) => [c.from.name, c.to.name]);
  const key = (c: (typeof all)[number]) => `${c.from.eva}|${c.to.eva}`;
  const c = all.find((x) => key(x) === (picked ?? `${from}|${to}`)) ?? all[0];

  return (
    <section className="sm:pt-4">
      <SubTitle href="/">Welche Fahrt fehlt?</SubTitle>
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
                  <Select
                    aria-label="Verbindung"
                    className="font-semibold"
                    value={key(c)}
                    onChange={(e) => setPicked(e.target.value)}
                  >
                    {all.map((x) => (
                      <option key={key(x)} value={key(x)}>
                        {shortName(x.from.name, names)} –{" "}
                        {shortName(x.to.name, names)}
                      </option>
                    ))}
                  </Select>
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
                  ready={ready}
                  name={shortName(c.to.name, names)}
                />
                {c.both && (
                  <Direction
                    key={`her${key(c)}${day}`}
                    from={c.to}
                    to={c.from}
                    day={day}
                    ready={ready}
                    name={shortName(c.from.name, names)}
                  />
                )}
              </div>
            </>
          )}
          <Button asChild variant="secondary" className="w-full sm:w-auto">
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
  ready,
  name,
}: {
  from: Station;
  to: Station;
  day: string;
  ready: boolean;
  name: string;
}) {
  const { checkIn, busy } = useCheckIn();
  const [more, setMore] = React.useState(false);
  const { data, error, mutate } = useSWR<PastTrip[], Error>(
    ready ? `/api/past?from=${from.eva}&to=${to.eva}&day=${day}` : null,
  );
  const main = data?.filter((t) => !t.minor) ?? [];
  const rest = (data?.length ?? 0) - main.length;

  return (
    <div>
      <h2 className="mb-3 text-lg font-semibold">
        Nach {name}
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
        <div className="space-y-3">
          {main.length === 0 && !more && (
            <p className="text-sm text-muted-foreground">
              Keine Verspätung ab 20 min
            </p>
          )}
          <ul className="divide-y divide-rule overflow-hidden rounded-2xl bg-card empty:hidden">
            {(more ? data : main).map((t) => (
              <TripRow
                key={t.id}
                t={t}
                disabled={busy}
                onClick={() => checkIn(t.id)}
              />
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
