"use client";

import { useRouter, useSearchParams } from "next/navigation";

import { currentMonth } from "@/lib/format";
import { useStatus } from "@/components/app-shell";

const MONTH = /^\d{4}-\d{2}$/;

/** Angezeigter Monat aus ?month=, Standard: aktueller Monat der Tracker-Uhr (Demo: Zeitraffer) */
export function useMonth(): {
  month: string;
  thisMonth: string;
  setMonth: (m: string) => void;
} {
  const router = useRouter();
  const params = useSearchParams();
  const { data: status } = useStatus();
  const q = params.get("month");
  const thisMonth = status?.now.slice(0, 7) ?? currentMonth();
  const month = q && MONTH.test(q) ? q : thisMonth;
  const setMonth = (m: string) =>
    router.replace(m === thisMonth ? "?" : `?month=${m}`, { scroll: false });
  return { month, thisMonth, setMonth };
}
