"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { currentMonth, monthLabel, serviceDate, shiftMonth } from "@/lib/format";
import type { MonthDelays, Profile } from "@/lib/types";
import { Board, BoardRow, BoardSkeleton, ErrorNotice, Flip, Notice } from "@/components/board";
import { DelayTile, LineBadge, Route, Stamp } from "@/components/bits";
import { useStatus } from "@/components/app-shell";

const MONTH = /^\d{4}-\d{2}$/;

const navBtn =
  "flex size-8 items-center justify-center rounded-sm text-tafel-foreground/75 transition-colors outline-none hover:bg-tafel-foreground/10 hover:text-tafel-foreground focus-visible:outline-2 focus-visible:outline-gelb disabled:pointer-events-none disabled:opacity-30 [&_svg]:size-4";

/** Bestätigte Fahrten eines Monats, blätterbar über ?month= */
export function MonthBoard() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: status } = useStatus();
  const q = params.get("month");
  // Standard: aktueller Monat der Tracker-Uhr (im Demo-Modus läuft sie im Zeitraffer)
  const thisMonth = status?.now.slice(0, 7) ?? currentMonth();
  const month = q && MONTH.test(q) ? q : thisMonth;
  const setMonth = (m: string) => router.replace(m === thisMonth ? "?" : `?month=${m}`, { scroll: false });

  const { data, error, mutate } = useSWR<MonthDelays>(`/api/delays?month=${month}`, { keepPreviousData: true });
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
              <span className="text-tafel-foreground/60">
                · <Flip value={n} /> {n === 1 ? "Fahrt" : "Fahrten"}
              </span>
            )}
          </>
        }
        aside={
          <div className="-mr-2 flex items-center">
            <button className={navBtn} onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Vormonat">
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
          <Notice title="Noch keine Fahrten in diesem Monat.">Was du oben bestätigst, landet hier.</Notice>
        ) : (
          cases.map((c) => (
            <BoardRow key={c.id}>
              <div className="w-16 shrink-0 font-display text-[15px] font-semibold tabular-nums sm:w-20">
                {serviceDate(c.service_date)}
              </div>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="text-pretty">
                  <Route from={c.from_name} to={c.to_name} />
                </p>
                <div className="flex items-center gap-2">
                  <LineBadge name={c.line} />
                  {c.claimed && <Stamp>beantragt</Stamp>}
                </div>
              </div>
              <DelayTile minutes={c.max_delay_min} />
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
  const { data: p } = useSWR<Profile>("/api/profile", { revalidateOnFocus: false });
  return (
    <p className="min-h-4 text-xs text-muted-foreground">
      {p && (
        <>
          Antrag auf {p.first_name} {p.last_name} · Deutschlandticket {p.contract_number} · Auszahlung auf {p.iban}
        </>
      )}
    </p>
  );
}
