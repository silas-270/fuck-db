"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";

import { TripSearch } from "@/components/trip-search";

/** Vergessene Fahrt suchen; ?from= und ?to= wählen die Verbindung vor */
export default function SearchPage() {
  return (
    <React.Suspense fallback={null}>
      <Search />
    </React.Suspense>
  );
}

function Search() {
  const params = useSearchParams();
  return (
    <TripSearch from={params.get("from") ?? ""} to={params.get("to") ?? ""} />
  );
}
