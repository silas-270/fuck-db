"use client";

import * as React from "react";
import Link from "next/link";
import useSWR from "swr";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { monthLabel, shiftMonth } from "@/lib/format";
import type { MonthDelays } from "@/lib/types";
import { useProfileSummary } from "@/components/profile-board";
import { profileComplete } from "@/lib/profile";
import { useMonth } from "@/lib/use-month";
import {
  Board,
  BoardSkeleton,
  ErrorNotice,
  Flip,
  Notice,
  LongList,
} from "@/components/board";
import { Button } from "@/components/ui/button";
import { MonthRow } from "@/components/case-rows";

/** Bestätigte Fahrten eines Monats, blätterbar über ?month= */
export function MonthBoard() {
  const { month, thisMonth, setMonth } = useMonth();

  const { data, error, mutate } = useSWR<MonthDelays>(
    `/api/delays?month=${month}`,
    { keepPreviousData: true },
  );
  const stale = !!data && data.month !== month; // beim Blättern: alte Liste gedimmt, statt Skeleton-Flackern
  const cases = data?.cases;
  const n = cases?.length ?? 0;

  return (
    <div className="space-y-3">
      <Board
        busy={stale}
        title={
          <>
            {monthLabel(month)}
            {cases && !stale && (
              <span className="font-normal text-muted-foreground">
                · <Flip value={n} /> {n === 1 ? "Fahrt" : "Fahrten"}
              </span>
            )}
          </>
        }
        aside={
          <div className="-mr-2 flex items-center">
            <Button
              variant="ghost"
              size="icon-sm"
              className="text-muted-foreground"
              onClick={() => setMonth(shiftMonth(month, -1))}
              aria-label="Vormonat"
            >
              <ChevronLeft />
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              className="text-muted-foreground"
              onClick={() => setMonth(shiftMonth(month, 1))}
              disabled={month >= thisMonth}
              aria-label="Folgemonat"
            >
              <ChevronRight />
            </Button>
          </div>
        }
      >
        {error && !data ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !cases ? (
          <BoardSkeleton rows={2} />
        ) : n === 0 ? (
          <Notice title="Noch keine Fahrten" />
        ) : (
          <LongList key={data?.month} items={cases}>
            {(c) => <MonthRow key={c.id} c={c} />}
          </LongList>
        )}
      </Board>
      <ProfileHint />
    </div>
  );
}

/** Fehlt fürs Beantragen noch etwas im Profil? Sonst nichts: Konto und Adresse zeigt die Bestätigung. */
function ProfileHint() {
  const { profile: p, hasProfile } = useProfileSummary();
  const missing =
    hasProfile === false
      ? "Profil anlegen"
      : p && !profileComplete(p)
        ? "Profil ergänzen"
        : null;
  if (!missing) return null;
  return (
    <p className="px-1 text-xs text-muted-foreground">
      Für den Antrag fehlt noch etwas:{" "}
      <Link href="/konto/" className="font-medium text-primary hover:underline">
        {missing}
      </Link>
    </p>
  );
}
