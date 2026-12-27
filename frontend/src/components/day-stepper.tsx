"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { dayLabel, shiftDay } from "@/lib/format";
import { Button } from "@/components/ui/button";

/** Tag wählen: einen vor oder zurück, oder auf den Tag tippen für den Kalender */
export function DayStepper({
  day,
  min,
  max,
  onChange,
}: {
  day: string;
  min: string;
  max: string;
  onChange: (day: string) => void;
}) {
  const input = React.useRef<HTMLInputElement>(null);
  const step = (by: number) => onChange(shiftDay(day, by));
  return (
    <div className="flex h-12 items-center rounded-xl bg-field px-0.5">
      <Button
        variant="ghost"
        size="icon"
        aria-label="Tag davor"
        disabled={day <= min}
        onClick={() => step(-1)}
      >
        <ChevronLeft />
      </Button>
      <div className="relative flex h-11 flex-1 sm:h-10 items-center justify-center rounded-lg font-semibold tabular-nums hover:bg-accent has-focus-visible:ring-[3px] has-focus-visible:ring-ring">
        <span aria-hidden>{dayLabel(day, max)}</span>
        <input
          ref={input}
          type="date"
          aria-label="Tag"
          value={day}
          min={min}
          max={max}
          // Sonst öffnet am Rechner nur das kleine Symbol den Kalender
          onClick={() => input.current?.showPicker?.()}
          onChange={(e) => {
            const d = e.target.value;
            if (d && d >= min && d <= max) onChange(d);
          }}
          className="absolute inset-0 size-full cursor-pointer opacity-0"
        />
      </div>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Tag danach"
        disabled={day >= max}
        onClick={() => step(1)}
      >
        <ChevronRight />
      </Button>
    </div>
  );
}
