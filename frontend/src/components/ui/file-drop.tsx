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
        "flex cursor-pointer flex-col items-center gap-3 rounded-lg border border-dashed border-muted-foreground/50 px-4 py-7 text-center transition-colors hover:bg-accent has-focus-visible:ring-[3px] has-focus-visible:ring-ring",
        over && "border-primary bg-accent",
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
      <span className="flex size-10 items-center justify-center rounded-lg bg-gelb text-gelb-foreground">
        <Upload className="size-5" />
      </span>
      <span>
        <span className="block text-sm font-semibold">{label}</span>
        <span className="block text-xs text-muted-foreground">{hint}</span>
      </span>
    </label>
  );
}
