"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { AlertTriangle, CalendarX2, ChevronLeft, ChevronRight, Download, User } from "lucide-react";

import { currentMonth, monthLabel, serviceDate, shiftMonth } from "@/lib/format";
import type { DelayCase, MonthDelays, Profile, Status } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, PageHeader } from "@/components/app-shell";
import { CoupledNote, DelayFigure, StopsTable, TimePair } from "@/components/case-parts";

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
  const month = q && MONTH.test(q) ? q : (status?.now.slice(0, 7) ?? currentMonth());
  const setMonth = (m: string) => router.replace(`?month=${m}`, { scroll: false });

  const { data, error, isLoading } = useSWR<MonthDelays>(`/api/delays?month=${month}`);
  const cases = data?.cases;

  function download() {
    if (!data) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `verspaetungen-${month}.json` });
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <>
      <PageHeader title="Monatsübersicht" description="Bestätigte Verspätungen, Grundlage für den Antrag.">
        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-md border shadow-xs">
            <Button variant="ghost" size="icon" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Vormonat">
              <ChevronLeft />
            </Button>
            <span className="min-w-36 text-center text-sm font-medium">{monthLabel(month)}</span>
            <Button variant="ghost" size="icon" onClick={() => setMonth(shiftMonth(month, 1))} aria-label="Folgemonat">
              <ChevronRight />
            </Button>
          </div>
          <Button variant="outline" onClick={download} disabled={!data} title="Als JSON herunterladen">
            <Download /> JSON
          </Button>
        </div>
      </PageHeader>

      <div className="grid gap-6">
        <ProfileCard />

        <div className="grid gap-3">
          <div className="flex items-baseline justify-between">
            <h2 className="font-medium">Bestätigte Verspätungen</h2>
            {cases && (
              <span className="text-sm text-muted-foreground">
                {cases.length} {cases.length === 1 ? "Fahrt" : "Fahrten"}
              </span>
            )}
          </div>
          {error ? (
            <EmptyState icon={<AlertTriangle />} title="Konnte nicht laden">
              {error.message}
            </EmptyState>
          ) : isLoading || !cases ? (
            <Skeleton className="h-40 rounded-xl" />
          ) : cases.length === 0 ? (
            <EmptyState icon={<CalendarX2 />} title="Keine bestätigten Verspätungen">
              in {monthLabel(month)}
            </EmptyState>
          ) : (
            <Card className="gap-0 py-0">
              {cases.map((c, i) => (
                <React.Fragment key={c.id}>
                  {i > 0 && <Separator />}
                  <ConfirmedRow c={c} />
                </React.Fragment>
              ))}
            </Card>
          )}
        </div>
      </div>
    </>
  );
}

function ConfirmedRow({ c }: { c: DelayCase }) {
  return (
    <div className="grid gap-3 p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{serviceDate(c.service_date)}</span>
            <Badge variant="secondary" className="font-semibold">
              {c.line}
            </Badge>
            <span className="text-muted-foreground">Zug {c.train_number}</span>
            {c.claimed && <Badge variant="success">beantragt</Badge>}
          </div>
          <p>
            {c.from_name} <span className="text-muted-foreground">→</span> {c.to_name}
          </p>
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
            <span>
              <span className="text-muted-foreground">Ab </span>
              <TimePair planned={c.planned_dep} actual={c.actual_dep} />
            </span>
            <span>
              <span className="text-muted-foreground">An </span>
              <TimePair planned={c.planned_arr} actual={c.actual_arr} delay={c.arr_delay_min} />
            </span>
            {c.cause_codes.length > 0 && <span className="text-muted-foreground">Grund: {c.cause_codes.join(", ")}</span>}
          </div>
        </div>
        <div className="text-right">
          <DelayFigure minutes={c.max_delay_min} className="justify-end [&>span:first-child]:text-2xl" />
          {c.max_delay_station && <p className="text-xs text-muted-foreground">in {c.max_delay_station}</p>}
        </div>
      </div>
      <CoupledNote c={c} />
      <StopsTable c={c} />
    </div>
  );
}

function ProfileCard() {
  const { data: p } = useSWR<Profile>("/api/profile", { revalidateOnFocus: false });
  return (
    <Card className="gap-4">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <User className="size-4" /> Antragsteller
        </CardTitle>
        <CardDescription>Aus den Umgebungsvariablen des Backends</CardDescription>
      </CardHeader>
      <CardContent>
        {!p ? (
          <Skeleton className="h-20" />
        ) : (
          <dl className="grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
            <Field label="Name">
              {p.first_name} {p.last_name}
            </Field>
            <Field label="Vertragsnummer">{p.contract_number}</Field>
            <Field label="Adresse">
              {p.street}, {p.zip} {p.city}
            </Field>
            <Field label="IBAN">
              <span className="font-mono">{p.iban}</span>
            </Field>
            <Field label="E-Mail">{p.email}</Field>
            <Field label="Kontoinhaber">{p.account_holder}</Field>
          </dl>
        )}
      </CardContent>
    </Card>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
