"use client";

import * as React from "react";
import { useSearchParams } from "next/navigation";

import { TripQuestions } from "@/components/trip-questions";

/** Nach dem Tipp auf eine Fahrt: klären, was die App nicht wissen kann */
export default function TripPage() {
  return (
    <React.Suspense fallback={null}>
      <Trip />
    </React.Suspense>
  );
}

function Trip() {
  const id = useSearchParams().get("id") ?? "";
  return <TripQuestions key={id} id={id} />;
}
