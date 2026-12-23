"use client";

import * as React from "react";
import { Sparkles } from "lucide-react";

import type { DelayCase } from "@/lib/types";
import { Button } from "@/components/ui/button";

/** KI-Knopf rechts im Kopf von „Bestätigt“. Bekommt den angezeigten Monat und dessen bestätigte Fahrten. */
export function MonthAi({
  month,
  cases,
}: {
  month: string; // "2026-12"
  cases: DelayCase[];
}) {
  const [busy, setBusy] = React.useState(false); // Kringel statt Icon, Knopf gesperrt

  async function run() {
    setBusy(true);
    try {
      // TODO: Hier kommt das Feature rein
      console.log("KI-Knopf", month, cases);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Button
      variant="ai"
      size="icon-sm"
      onClick={run}
      busy={busy}
      title="KI"
      aria-label="KI"
    >
      <Sparkles className="fill-current" />
    </Button>
  );
}
