"use client";

import * as React from "react";
import useSWR from "swr";

import type { Chain } from "@/lib/types";

/** ✗ an einer Route, deren Zug auch in einer anderen steckt (A→B→C und A→B→D): Der Fall bleibt offen, nur diese
    Route verschwindet. Das weiß allein der Browser, das Backend baut die Routen jedes Mal neu. */
const KEY = "tracker.hiddenRoutes";
const listeners = new Set<() => void>();

const read = () => localStorage.getItem(KEY) ?? "[]";

function parse(raw: string): string[] {
  try {
    const v = JSON.parse(raw);
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}

export function hideRoute(id: string) {
  const ids = parse(read()).filter((x) => x !== id);
  localStorage.setItem(KEY, JSON.stringify([...ids, id].slice(-200)));
  listeners.forEach((cb) => cb());
}

/** Ohne die weggeklickten; steckt ein Fall sonst in keiner Route mehr, kommt seine wieder: Kein Fall geht verloren. */
export function visibleRoutes(all: Chain[], hidden: string[]): Chain[] {
  const shown = all.filter((c) => !hidden.includes(c.id));
  const covered = new Set(shown.flatMap((c) => c.case_ids));
  return all.filter(
    (c) =>
      !hidden.includes(c.id) || c.case_ids.some((id) => !covered.has(id)),
  );
}

/** Fälle, die nur in dieser Route stecken: die löscht ✗ */
export function ownCases(c: Chain, visible: Chain[]): number[] {
  const others = new Set(
    visible.filter((x) => x.id !== c.id).flatMap((x) => x.case_ids),
  );
  return c.case_ids.filter((id) => !others.has(id));
}

/** Anschluss-Varianten zusammen: gleicher erster Zug, gleiches Ziel. Reihenfolge wie geliefert. */
export function groupRoutes(routes: Chain[]): Chain[][] {
  const groups = new Map<string, Chain[]>();
  for (const c of routes) {
    const l = c.legs[0];
    const key = [
      l.planned_dep,
      l.line,
      l.train_number,
      c.from_name,
      c.to_name,
    ].join("|");
    const g = groups.get(key);
    if (g) g.push(c);
    else groups.set(key, [c]);
  }
  return [...groups.values()];
}

export function useRoutes(active: boolean) {
  const raw = React.useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    read,
    () => "[]",
  );
  const { data, error, mutate } = useSWR<Chain[]>(
    active ? "/api/review/routes" : null,
    { refreshInterval: 30_000 },
  );
  const routes = React.useMemo(
    () => data && visibleRoutes(data, parse(raw)),
    [data, raw],
  );
  return { routes, error, mutate };
}
