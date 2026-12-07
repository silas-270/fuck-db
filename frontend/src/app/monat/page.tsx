"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { AlertTriangle, CalendarCheck, ChevronLeft, ChevronRight } from "lucide-react";

import { currentMonth, monthLabel, serviceDate, shiftMonth } from "@/lib/format";
import type { MonthDelays, Profile, Status } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/app-shell";
import { DelayTile, LineBadge, Route } from "@/components/bits";

const MONTH = /^\d{4}-\d{2}$/;

export default function MonthPage() {
  return (
    <React.Suspense>
      <MonthView />
    </React.Suspense>
  );
}

function MonthView() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: status } = useSWR<Status>("/api/status");
  const q = params.get("month");
  // Standard: aktueller Monat der Tracker-Uhr (im Demo-Modus läuft sie im Zeitraffer)
  const thisMonth = status?.now.slice(0, 7) ?? currentMonth();
  const month = q && MONTH.test(q) ? q : thisMonth;
  const setMonth = (m: string) => router.replace(`?month=${m}`, { scroll: false });

  const { data, error } = useSWR<MonthDelays>(`/api/delays?month=${month}`);
  const cases = data?.cases;
  const n = cases?.length ?? 0;

  return (
    <>
      <div className="mb-6 flex items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">{monthLabel(month)}</h1>
          {n > 0 && (
            <p className="text-sm text-muted-foreground">
              {n} {n === 1 ? "Verspätung" : "Verspätungen"} für den Antrag
            </p>
          )}
        </div>
        <div className="flex gap-1">
          <Button variant="outline" size="icon" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Vormonat">
            <ChevronLeft />
          </Button>
          <Button
            variant="outline"
            size="icon"
            onClick={() => setMonth(shiftMonth(month, 1))}
            disabled={month >= thisMonth}
            aria-label="Folgemonat"
          >
            <ChevronRight />
          </Button>
        </div>
      </div>

      {error ? (
        <EmptyState icon={<AlertTriangle />} title="Konnte nicht laden">
          {error.message}
        </EmptyState>
      ) : !cases ? (
        <Skeleton className="h-40 rounded-xl" />
      ) : n === 0 ? (
        <EmptyState icon={<CalendarCheck />} title="Noch nichts in diesem Monat">
          Was du unter „Prüfen“ bestätigst, landet hier.
        </EmptyState>
      ) : (
        <ul className="divide-y overflow-hidden rounded-xl border bg-background shadow-xs">
          {cases.map((c) => (
            <li key={c.id} className="flex items-center gap-4 px-4 py-3">
              <DelayTile minutes={c.max_delay_min} className="size-12 [&>span:first-child]:text-base" />
              <div className="min-w-0 flex-1 space-y-1">
                <p className="truncate font-medium">
                  <Route from={c.from_name} to={c.to_name} />
                </p>
                <p className="flex items-center gap-2 text-sm text-muted-foreground">
                  {serviceDate(c.service_date)}
                  <LineBadge name={c.line} />
                </p>
              </div>
              {c.claimed && <Badge variant="success">beantragt</Badge>}
            </li>
          ))}
        </ul>
      )}

      <Applicant />
    </>
  );
}

/** Für wen der Antrag rausgeht, in einer Zeile */
function Applicant() {
  const { data: p } = useSWR<Profile>("/api/profile", { revalidateOnFocus: false });
  if (!p) return null;
  return (
    <p className="mt-6 text-center text-xs text-muted-foreground">
      Antrag auf {p.first_name} {p.last_name} · Deutschlandticket {p.contract_number} · Auszahlung auf {p.iban}
    </p>
  );
}
