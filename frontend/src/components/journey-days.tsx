"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";

import { serviceDate } from "@/lib/format";
import type { Journey } from "@/lib/types";
import { cn } from "@/lib/utils";
import { LongList, Trips } from "@/components/board";
import { Button } from "@/components/ui/button";

/** Reisen nach Tagen, der neueste offen. Was nur vielleicht passiert ist, liegt am Ende des Tages unter
    „Fahrt nicht dabei?“: So fehlt nichts, und die Liste bleibt trotzdem kurz. */
export function JourneyDays({
  journeys,
  children,
}: {
  journeys: Journey[];
  children: (j: Journey) => React.ReactNode;
}) {
  const days = [...new Set(journeys.map((j) => j.planned_dep.slice(0, 10)))];
  const [picked, setPicked] = React.useState<string | null>(); // undefined: noch nichts gewählt
  const [more, setMore] = React.useState<string | null>(null);
  const open = picked === undefined ? days[0] : picked;

  return (
    <LongList items={days}>
      {(day) => {
        const all = journeys.filter((j) => j.planned_dep.startsWith(day));
        const likely = all.filter((j) => !j.hint);
        const maybe = all.filter((j) => j.hint);
        return (
          <React.Fragment key={day}>
            <li>
              <button
                type="button"
                aria-expanded={open === day}
                onClick={() => setPicked(open === day ? null : day)}
                className="flex h-12 w-full items-center gap-2 px-4 text-left outline-none hover:bg-muted focus-visible:bg-muted sm:px-5"
              >
                <span className="font-semibold">{serviceDate(day)}</span>
                {likely.length > 0 && <Trips n={likely.length} />}
                <ChevronDown
                  className={cn(
                    "ml-auto size-4 text-muted-foreground transition-transform",
                    open === day && "rotate-180",
                  )}
                />
              </button>
            </li>
            {open === day && (
              <>
                <LongList items={likely}>{children}</LongList>
                {maybe.length > 0 && (
                  <li className="flex">
                    <Button
                      variant="ghost"
                      className="h-12 flex-1 rounded-none text-muted-foreground"
                      aria-expanded={more === day}
                      onClick={() => setMore(more === day ? null : day)}
                    >
                      {more === day
                        ? "Weitere ausblenden"
                        : `Fahrt nicht dabei? ${maybe.length} weitere`}
                    </Button>
                  </li>
                )}
                {more === day && <LongList items={maybe}>{children}</LongList>}
              </>
            )}
          </React.Fragment>
        );
      }}
    </LongList>
  );
}
