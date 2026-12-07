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
import { EmptyState, List, ListRow, PageHeader } from "@/components/app-shell";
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
      <PageHeader title="Monat">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Vormonat">
            <ChevronLeft />
          </Button>
          <span className="min-w-32 text-center text-sm font-medium">{monthLabel(month)}</span>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => setMonth(shiftMonth(month, 1))}
            disabled={month >= thisMonth}
            aria-label="Folgemonat"
          >
            <ChevronRight />
          </Button>
        </div>
      </PageHeader>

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
        <List>
          {cases.map((c) => (
            <ListRow key={c.id}>
              <DelayTile minutes={c.max_delay_min} />
              <div className="min-w-0 flex-1 space-y-1">
                <p className="font-medium text-pretty">
                  <Route from={c.from_name} to={c.to_name} />
                </p>
                <p className="flex items-center gap-2 text-sm text-muted-foreground">
                  {serviceDate(c.service_date)}
                  <LineBadge name={c.line} />
                </p>
              </div>
              {c.claimed && <Badge variant="success">beantragt</Badge>}
            </ListRow>
          ))}
        </List>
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
