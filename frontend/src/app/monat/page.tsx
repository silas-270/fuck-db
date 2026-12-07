"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { BoardSkeleton, Board } from "@/components/board";

/** Die Monatsansicht ist jetzt Teil der Tafel; alte Links leiten weiter. */
export default function MonthRedirect() {
  const router = useRouter();
  React.useEffect(() => {
    const m = new URLSearchParams(window.location.search).get("month");
    router.replace(m ? `/?month=${m}` : "/");
  }, [router]);
  return (
    <Board title="Monat">
      <BoardSkeleton rows={2} />
    </Board>
  );
}
