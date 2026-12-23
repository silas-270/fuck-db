"use client";

import * as React from "react";

import type { Journey } from "@/lib/types";
import { LongList } from "@/components/board";

/** Reisen zum Prüfen, neueste zuerst. Was nur vielleicht passiert ist, kommt erst ganz am Ende hinter
    „Fahrt nicht dabei?“, im selben Knopf wie „Mehr ansehen“. */
export function JourneyList({
  journeys,
  children,
}: {
  journeys: Journey[];
  children: (j: Journey) => React.ReactNode;
}) {
  return (
    <LongList
      items={journeys.filter((j) => !j.hint)}
      rest={journeys.filter((j) => j.hint)}
      restLabel={(n) => `Fahrt nicht dabei? ${n} weitere`}
    >
      {children}
    </LongList>
  );
}
