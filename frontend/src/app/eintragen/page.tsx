"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";

import { TripEntry } from "@/components/trip-entry";

/** Fahrt Zug für Zug eintragen. ?checkin= ersetzt eine eingecheckte Fahrt, deren Antworten nicht passten;
    ?from=, ?to= und ?day= kommen aus der Suche. */
export default function EntryPage() {
  return (
    <React.Suspense fallback={null}>
      <Entry />
    </React.Suspense>
  );
}

function Entry() {
  const params = useSearchParams();
  return (
    <TripEntry
      checkin={Number(params.get("checkin")) || null}
      from={params.get("from")}
      to={params.get("to")}
      day={params.get("day")}
    />
  );
}
