"use client";

import * as React from "react";
import useSWR from "swr";

import { hm } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  allAnswered,
  answer,
  openQuestions,
  type Answers,
} from "@/lib/questions";
import type { LiveTripDetail, Question, Routes } from "@/lib/types";
import { LineBadge } from "@/components/bits";
import { ErrorNotice } from "@/components/board";
import { useCheckIn } from "@/components/checkins";
import { connections } from "@/components/connection-list";
import { BackTitle, Loading, TripLine } from "@/components/live-trips";
import { Button } from "@/components/ui/button";

/** Je offene Frage eine Karte; eine Antwort kann darunter weitere eröffnen. „Weiter“ erst, wenn alles klar ist. */
export function TripQuestions({ id }: { id: string }) {
  // Beim Antworten bleibt alles stehen: kein Neuladen im Hintergrund
  const { data, error, mutate } = useSWR<LiveTripDetail>(
    `/api/live/trip?id=${encodeURIComponent(id)}`,
    { revalidateOnFocus: false },
  );
  const { data: saved } = useSWR<Routes>("/api/routes");
  const [answers, setAnswers] = React.useState<Answers>({});
  const { checkIn, busy } = useCheckIn();

  // zurück zur Verbindung, so wie sie auf der Startseite steht
  const ends = data && [data.from.eva, data.to.eva];
  const c =
    ends &&
    connections(saved?.routes ?? []).find(
      (x) => ends.includes(x.from.eva) && ends.includes(x.to.eva),
    );

  return (
    <section className="mx-auto max-w-xl sm:pt-4">
      <BackTitle
        href={c ? `/unterwegs/?from=${c.from.eva}&to=${c.to.eva}` : "/"}
      >
        Deine Fahrt
      </BackTitle>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          <div className="rounded-xl bg-tafel">
            <TripLine t={data.trip} />
          </div>
          {openQuestions(data.questions, answers).map((q) => (
            <QuestionCard
              key={q.id}
              q={q}
              value={answers[q.id]}
              onPick={(o) => setAnswers((a) => answer(data.questions, a, q, o))}
            />
          ))}
          {allAnswered(data.questions, answers) && (
            <Button
              size="lg"
              className="w-full animate-flap"
              busy={busy}
              onClick={() => checkIn(id, answers)}
            >
              Weiter
            </Button>
          )}
        </div>
      )}
    </section>
  );
}

export function QuestionCard({
  q,
  value,
  onPick,
  disabled,
  children,
}: {
  q: Question;
  value: string | undefined;
  onPick: (option: string) => void;
  disabled?: boolean;
  children?: React.ReactNode;
}) {
  const title = React.useId();
  return (
    <div
      role="group"
      aria-labelledby={title}
      className="animate-flap rounded-2xl bg-card p-4 sm:p-5"
    >
      <h2 id={title} className="mb-3 text-lg font-semibold text-pretty">
        {q.text}
        {q.note && (
          <span className="block text-sm font-normal text-muted-foreground tabular-nums">
            {q.note}
          </span>
        )}
      </h2>
      <div className="grid grid-cols-2 gap-2.5">
        {q.options.map((o) => (
          <button
            key={o.id}
            type="button"
            disabled={disabled}
            aria-pressed={value === o.id}
            onClick={() => onPick(o.id)}
            className={cn(
              "flex min-h-20 flex-col items-start justify-center gap-2 rounded-xl px-4 py-3 text-left font-semibold outline-none transition focus-visible:ring-[3px] focus-visible:ring-ring active:scale-[0.98]",
              value === o.id
                ? "bg-gelb text-gelb-foreground"
                : "bg-tafel text-tafel-foreground hover:bg-[oklch(from_var(--tafel)_calc(l+0.04)_calc(c+0.01)_h)]",
            )}
          >
            <span>
              {o.label}
              {o.planned_arr && (
                <span className="block text-sm font-medium tabular-nums opacity-75">
                  an {hm(o.planned_arr)}
                </span>
              )}
            </span>
            <span className="flex flex-wrap gap-1">
              {o.lines.map((l) => (
                <LineBadge key={l} name={l} />
              ))}
            </span>
          </button>
        ))}
      </div>
      {children}
    </div>
  );
}
