"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";

import { LiveTrips } from "@/components/live-trips";

/** Nach dem Tipp auf eine Verbindung: ?from= und ?to= sind die beiden Endbahnhöfe */
export default function UnderwayPage() {
  return (
    <React.Suspense fallback={null}>
      <Underway />
    </React.Suspense>
  );
}

function Underway() {
  const params = useSearchParams();
  return (
    <LiveTrips from={params.get("from") ?? ""} to={params.get("to") ?? ""} />
  );
}
