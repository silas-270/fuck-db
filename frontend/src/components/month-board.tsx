"use client";

import * as React from "react";
import useSWR, { useSWRConfig } from "swr";

import { api } from "@/lib/api";
import { hm, serviceDate } from "@/lib/format";
import type { Claim, MonthDelays } from "@/lib/types";
import { useMonth } from "@/lib/use-month";
import {
  Board,
  BoardSkeleton,
  ErrorNotice,
  Notice,
  LongList,
  Trips,
} from "@/components/board";
import { useStatus } from "@/components/app-shell";
import { Route } from "@/components/bits";
import { MonthAi } from "@/components/month-ai";
import { MonthRow } from "@/components/case-rows";
import { RemoveButton } from "@/components/remove-button";

/** Bestätigte Fahrten des Monats, den das Dashboard zeigt. `hideEmpty`: leer ganz weglassen, die Prüfliste bekommt dann
    die volle Breite (page.tsx erkennt die Tafel an `data-month`) */
export function MonthBoard({ hideEmpty = false }: { hideEmpty?: boolean }) {
  const { month } = useMonth();

  const { data, error, mutate: mutateMonth } = useSWR<MonthDelays>(
    `/api/delays?month=${month}`,
    { keepPreviousData: true },
  );
  // Schon beantragt: Die Liste bleibt, wie die Bahn sie bekommen hat
  const { data: claim, mutate: mutateClaim } = useSWR<Claim>(
    `/api/claim?month=${month}`,
  );
  const sent = !!claim?.sent_at;
  const { mutate: mutateStatus } = useStatus();
  const { mutate } = useSWRConfig();
  const mutateReview = () => mutate("/api/review");
  const stale = !!data && data.month !== month; // beim Blättern: alte Liste gedimmt, statt Skeleton-Flackern
  const cases = data?.cases;
  const n = cases?.length ?? 0;

  if (hideEmpty && cases && n === 0) return null;
  return (
    <div data-month>
      <Board
        busy={stale}
        title={
          <>
            Bestätigt
            {cases && !stale && <Trips n={n} />}
          </>
        }
        aside={
          cases && n > 0 && !stale && <MonthAi month={month} cases={cases} />
        }
      >
        {error && !data ? (
          <ErrorNotice error={error} onRetry={() => mutateMonth()} />
        ) : !cases ? (
          <BoardSkeleton rows={2} />
        ) : n === 0 ? (
          <Notice title="Noch keine Fahrten" />
        ) : (
          <LongList key={data?.month} items={cases}>
            {(c) => (
              <MonthRow key={c.id} c={c}>
                {!sent && (
                  <RemoveButton
                    what="Fahrt"
                    remove={() =>
                      api(`/api/delays/${c.id}`, { method: "DELETE" })
                    }
                    onRemoved={() => {
                      mutateMonth();
                      mutateClaim();
                      mutateStatus();
                      mutateReview(); // steht wieder zur Prüfung
                    }}
                  >
                    Die Fahrt am {serviceDate(c.service_date)} um{" "}
                    {hm(c.planned_dep)}, <Route from={c.from_name} to={c.to_name} />, zählt
                    dann nicht mehr für den Antrag.
                  </RemoveButton>
                )}
              </MonthRow>
            )}
          </LongList>
        )}
      </Board>
    </div>
  );
}
