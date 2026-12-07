"use client";

import * as React from "react";
import useSWR from "swr";
import { Check, MapPin } from "lucide-react";

import type { Station } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = React.useState(value);
  React.useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Bahnhofssuche mit Trefferliste; `value` ist der gewählte Bahnhof (oder null) */
export function StationPicker({
  id,
  label,
  placeholder,
  value,
  onChange,
  autoFocus,
}: {
  id: string;
  label: string;
  placeholder: string;
  value: Station | null;
  onChange: (s: Station | null) => void;
  autoFocus?: boolean;
}) {
  const [q, setQ] = React.useState(value?.name ?? "");
  const [open, setOpen] = React.useState(false);
  const [active, setActive] = React.useState(0);
  const dq = useDebounced(q.trim(), 200);
  const searching = !value && dq.length >= 2;
  const { data: hits, isLoading } = useSWR<Station[]>(
    searching ? `/api/stations?q=${encodeURIComponent(dq)}` : null,
    { keepPreviousData: true },
  );
  const list = (hits ?? []).slice(0, 8);

  function pick(s: Station) {
    onChange(s);
    setQ(s.name);
    setOpen(false);
  }

  function onKey(e: React.KeyboardEvent) {
    if (!open || !list.length) return;
    if (e.key === "ArrowDown") setActive((a) => Math.min(a + 1, list.length - 1));
    else if (e.key === "ArrowUp") setActive((a) => Math.max(a - 1, 0));
    else if (e.key === "Enter") pick(list[active]);
    else if (e.key === "Escape") setOpen(false);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  return (
    <div className="relative grid gap-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="relative">
        <MapPin className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          id={id}
          value={q}
          placeholder={placeholder}
          autoComplete="off"
          autoFocus={autoFocus}
          className={cn("pl-9", value && "border-success/60 pr-9 font-medium")}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
            setActive(0);
            if (value) onChange(null);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKey}
          role="combobox"
          aria-expanded={open}
          aria-controls={`${id}-list`}
        />
        {value && <Check className="absolute top-1/2 right-3 size-4 -translate-y-1/2 text-success" />}
      </div>
      {open && searching && (
        <div
          id={`${id}-list`}
          role="listbox"
          className="absolute top-full z-50 mt-1 w-full overflow-hidden rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
        >
          {list.length ? (
            list.map((s, i) => (
              <button
                key={s.eva}
                type="button"
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setActive(i)}
                onClick={() => pick(s)}
                className={cn(
                  "flex w-full items-center rounded-sm px-2 py-1.5 text-left text-sm",
                  i === active && "bg-accent text-accent-foreground",
                )}
              >
                {s.name}
              </button>
            ))
          ) : (
            <p className="px-2 py-1.5 text-sm text-muted-foreground">{isLoading ? "Suche …" : "Keine Treffer."}</p>
          )}
        </div>
      )}
    </div>
  );
}
