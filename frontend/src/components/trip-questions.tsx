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
import { SubTitle } from "@/components/app-shell";
import { LineBadge } from "@/components/bits";
import { ErrorNotice } from "@/components/board";
import { useCheckIn } from "@/components/checkins";
import { connections } from "@/components/connection-list";
import { Loading } from "@/components/live-trips";
import { TripLine } from "@/components/trip-row";
import { Button } from "@/components/ui/button";

/** Je offene Frage ein Block, jede Antwort eine Fläche; eine Antwort kann darunter weitere eröffnen. „Weiter“ erst, wenn alles klar ist. */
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
      <SubTitle
        href={c ? `/unterwegs/?from=${c.from.eva}&to=${c.to.eva}` : "/"}
      >
        Deine Fahrt
      </SubTitle>
      {error && !data ? (
        <ul className="rounded-xl bg-card">
          <ErrorNotice error={error} onRetry={() => mutate()} />
        </ul>
      ) : !data ? (
        <Loading />
      ) : (
        <div className="space-y-6">
          <div className="rounded-2xl bg-card px-4 py-4">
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
      className="animate-flap"
    >
      <h2 id={title} className="mb-3 text-xl leading-tight font-semibold tracking-tight text-pretty">
        {q.text}
        {q.note && (
          <span className="mt-1 block text-sm font-normal tracking-normal text-muted-foreground tabular-nums">
            {q.note}
          </span>
        )}
      </h2>
      <div className="space-y-3">
        {q.options.map((o) => {
          const on = value === o.id;
          return (
            <button
              key={o.id}
              type="button"
              disabled={disabled}
              aria-pressed={on}
              onClick={() => onPick(o.id)}
              className={cn(
                "flex min-h-16 w-full items-center gap-3 rounded-2xl px-4 py-3 text-left text-lg leading-tight font-semibold outline-none transition focus-visible:focus-ring focus-visible:outline-offset-2 active:scale-[0.98]",
                on
                  ? "bg-gelb text-gelb-foreground"
                  : "bg-card hover:bg-accent",
              )}
            >
              <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-2">
                {o.label}
                <span className="flex flex-wrap gap-1">
                  {o.lines.map((l) => (
                    <LineBadge key={l} name={l} />
                  ))}
                </span>
              </span>
              {o.planned_arr && (
                <span className="shrink-0 tabular-nums">
                  <span className="text-sm font-medium opacity-70">an</span>{" "}
                  {hm(o.planned_arr)}
                </span>
              )}
            </button>
          );
        })}
      </div>
      {children}
    </div>
  );
}
