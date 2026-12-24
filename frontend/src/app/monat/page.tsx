"use client";

import * as React from "react";

import { Board, BoardSkeleton } from "@/components/board";
import { ClaimSection } from "@/components/claim-meter";
import { MonthBoard } from "@/components/month-board";

/** Der Monat: Stand des Antrags und die bestätigten Fahrten */
export default function MonthPage() {
  return (
    <div className="space-y-6">
      <h1 className="sr-only">Monat</h1>
      <React.Suspense fallback={null}>
        <ClaimSection />
      </React.Suspense>
      <React.Suspense
        fallback={
          <Board title="Bestätigt">
            <BoardSkeleton rows={2} />
          </Board>
        }
      >
        <MonthBoard />
      </React.Suspense>
    </div>
  );
}
