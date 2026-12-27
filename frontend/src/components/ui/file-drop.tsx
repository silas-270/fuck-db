"use client";

import * as React from "react";
import { Upload } from "lucide-react";

import { cn } from "@/lib/utils";

/** Ablagefläche für eine Datei: klicken oder hineinziehen. Auswahl prüft und zeigt der Aufrufer. */
export function FileDrop({
  accept,
  label,
  hint,
  onFile,
}: {
  accept: string;
  label: string;
  hint: string;
  onFile: (file: File) => void;
}) {
  const [over, setOver] = React.useState(false);
  return (
    <label
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
      className={cn(
        "flex cursor-pointer flex-col items-center gap-3 rounded-xl bg-field px-4 py-7 text-center transition-colors hover:bg-secondary has-focus-visible:ring-[3px] has-focus-visible:ring-ring",
        over && "ring-2 ring-primary",
      )}
    >
      <input
        type="file"
        accept={accept}
        className="sr-only"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = ""; // dieselbe Datei darf noch einmal gewählt werden
          if (f) onFile(f);
        }}
      />
      <Upload className="size-6" />
      <span>
        <span className="block text-sm font-semibold">{label}</span>
        <span className="block text-xs text-muted-foreground">{hint}</span>
      </span>
    </label>
  );
}
