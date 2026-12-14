"use client";

import * as React from "react";
import useSWR from "swr";
import { Popover as PopoverPrimitive } from "radix-ui";
import { Check } from "lucide-react";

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

/** Bahnhofssuche. Die Trefferliste liegt in einem Portal und wird so nicht vom Dialog abgeschnitten. */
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
  const [focused, setFocused] = React.useState(false);
  const [active, setActive] = React.useState(0);
  const dq = useDebounced(q.trim(), 150);
  const searching = !value && dq.length >= 2;
  const { data: hits, isLoading } = useSWR<Station[]>(
    searching ? `/api/stations?q=${encodeURIComponent(dq)}` : null,
    {
      keepPreviousData: true,
    },
  );
  const list = (hits ?? []).slice(0, 7);
  const open = focused && searching;

  function pick(s: Station) {
    onChange(s);
    setQ(s.name);
  }

  function onKey(e: React.KeyboardEvent) {
    if (!open || !list.length) return;
    if (e.key === "ArrowDown")
      setActive((a) => Math.min(a + 1, list.length - 1));
    else if (e.key === "ArrowUp") setActive((a) => Math.max(a - 1, 0));
    else if (e.key === "Enter") pick(list[active]);
    else if (e.key === "Escape") setFocused(false);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  return (
    <div className="grid gap-2">
      <Label htmlFor={id} className="text-sm font-medium">
        {label}
      </Label>
      <PopoverPrimitive.Root open={open}>
        <PopoverPrimitive.Anchor asChild>
          <div className="relative">
            <Input
              id={id}
              value={value ? value.name : q} // gewählter Bahnhof gewinnt, z. B. nach dem Tauschen
              placeholder={placeholder}
              autoComplete="off"
              autoFocus={autoFocus}
              className={cn(value && "pr-9 font-semibold")}
              onChange={(e) => {
                setQ(e.target.value);
                setActive(0);
                setFocused(true);
                if (value) onChange(null);
              }}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
              onKeyDown={onKey}
              role="combobox"
              aria-expanded={open}
              aria-controls={`${id}-list`}
            />
            {value && (
              <Check
                className="absolute top-1/2 right-3 size-4 -translate-y-1/2 text-success"
                strokeWidth={3}
              />
            )}
          </div>
        </PopoverPrimitive.Anchor>
        <PopoverPrimitive.Portal>
          <PopoverPrimitive.Content
            id={`${id}-list`}
            role="listbox"
            align="start"
            sideOffset={4}
            onOpenAutoFocus={(e) => e.preventDefault()}
            onCloseAutoFocus={(e) => e.preventDefault()}
            className="z-50 w-(--radix-popover-trigger-width) overflow-hidden rounded-lg border bg-popover p-1 shadow-xl shadow-black/15 text-popover-foreground data-[state=open]:animate-in data-[state=open]:fade-in-0"
          >
            {isLoading && !list.length ? (
              <p className="px-2 py-1.5 text-sm text-muted-foreground">
                Suche …
              </p>
            ) : list.length ? (
              list.map((s, i) => (
                <button
                  key={s.eva}
                  type="button"
                  role="option"
                  aria-selected={i === active}
                  onMouseDown={(e) => e.preventDefault()} // Fokus bleibt im Feld
                  onMouseEnter={() => setActive(i)}
                  onClick={() => pick(s)}
                  className={cn(
                    "flex w-full items-center rounded-md px-2 py-2 text-left text-sm",
                    i === active && "bg-accent text-accent-foreground",
                  )}
                >
                  {s.name}
                </button>
              ))
            ) : (
              <p className="px-2 py-1.5 text-sm text-muted-foreground">
                Kein Bahnhof gefunden.
              </p>
            )}
          </PopoverPrimitive.Content>
        </PopoverPrimitive.Portal>
      </PopoverPrimitive.Root>
    </div>
  );
}
