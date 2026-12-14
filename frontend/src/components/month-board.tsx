"use client";

import * as React from "react";
import Link from "next/link";
import useSWR from "swr";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { monthLabel, serviceDate, shiftMonth } from "@/lib/format";
import type { Claim, MonthDelays } from "@/lib/types";
import { maskIban } from "@/lib/vault";
import { useProfileSummary } from "@/components/profile-board";
import { profileComplete } from "@/lib/profile";
import { useMonth } from "@/lib/use-month";
import { cn } from "@/lib/utils";
import {
  Board,
  BoardRow,
  BoardSkeleton,
  ErrorNotice,
  Flip,
  Notice,
} from "@/components/board";
import { DelayTile, LineBadge, Route, Stamp } from "@/components/bits";

const navBtn =
  "flex size-8 items-center justify-center rounded-lg text-muted-foreground transition-colors outline-none hover:bg-accent hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-30 [&_svg]:size-4";

/** Bestätigte Fahrten eines Monats, blätterbar über ?month= */
export function MonthBoard() {
  const { month, thisMonth, setMonth } = useMonth();

  const { data, error, mutate } = useSWR<MonthDelays>(
    `/api/delays?month=${month}`,
    { keepPreviousData: true },
  );
  const { data: claim } = useSWR<Claim>(`/api/claim?month=${month}`, {
    keepPreviousData: true,
  });
  // Fälle, die im Antrag nicht zählen (Ankunft unter 20 min nach alter Regel, derselbe Zug doppelt)
  const skipped = new Map(
    (claim?.month === month ? claim.skipped : []).map((s) => [s.id, s.reason]),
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
            <button
              className={navBtn}
              onClick={() => setMonth(shiftMonth(month, -1))}
              aria-label="Vormonat"
            >
              <ChevronLeft />
            </button>
            <button
              className={navBtn}
              onClick={() => setMonth(shiftMonth(month, 1))}
              disabled={month >= thisMonth}
              aria-label="Folgemonat"
            >
              <ChevronRight />
            </button>
          </div>
        }
      >
        {error && !data ? (
          <ErrorNotice error={error} onRetry={() => mutate()} />
        ) : !cases ? (
          <BoardSkeleton rows={2} />
        ) : n === 0 ? (
          <Notice title="Noch keine Fahrten in diesem Monat.">
            Bestätigte Verspätungen landen hier.
          </Notice>
        ) : (
          cases.map((c) => (
            <BoardRow key={c.id}>
              <div className="w-14 shrink-0 text-sm font-medium text-muted-foreground tabular-nums sm:w-20">
                {serviceDate(c.service_date)}
              </div>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-pretty break-words">
                  <Route from={c.from_name} to={c.to_name} />
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <LineBadge name={c.line} />
                  {c.claimed && <Stamp>beantragt</Stamp>}
                  {skipped.has(c.id) && (
                    <span className="text-xs text-muted-foreground">
                      zählt nicht: {skipped.get(c.id)}
                    </span>
                  )}
                </div>
              </div>
              <DelayTile
                minutes={c.arr_delay_min ?? 0}
                className={cn(skipped.has(c.id) && "opacity-40")}
              />
            </BoardRow>
          ))
        )}
      </Board>
      <Applicant />
    </div>
  );
}

/** Für wen der Antrag rausgeht, in einer Zeile */
function Applicant() {
  const { profile: p, hasProfile } = useProfileSummary();
  return (
    <p className="min-h-4 px-1 text-xs break-words text-muted-foreground">
      {p && !profileComplete(p) ? (
        <>
          Im Profil fehlen noch Angaben für den Antrag.{" "}
          <Link
            href="/konto/"
            className="font-medium text-primary hover:underline"
          >
            Ergänzen
          </Link>
        </>
      ) : p ? (
        <>
          Antrag auf {p.first_name} {p.last_name} · Deutschlandticket{" "}
          {p.contract_number} · Auszahlung auf {maskIban(p.iban)}
        </>
      ) : hasProfile === false ? (
        <>
          Noch kein Profil für den Antrag.{" "}
          <Link
            href="/konto/"
            className="font-medium text-primary hover:underline"
          >
            Profil anlegen
          </Link>
        </>
      ) : hasProfile ? (
        <>
          Profil verschlüsselt.{" "}
          <Link
            href="/konto/"
            className="font-medium text-primary hover:underline"
          >
            Entsperren
          </Link>
        </>
      ) : null}
    </p>
  );
}
