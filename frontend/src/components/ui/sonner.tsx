"use client";

import { Toaster as Sonner, type ToasterProps } from "sonner";

/** Eckige Meldungen mit farbigem Balken links (gelb = ok, rot = Fehler) */
function Toaster(props: ToasterProps) {
  return (
    <Sonner
      theme="system"
      className="toaster group"
      toastOptions={{
        classNames: {
          toast:
            "!rounded-sm !border-[1.5px] !border-l-[6px] !border-border !border-l-gelb !bg-popover !text-popover-foreground !shadow-none !font-sans",
          error: "!border-l-destructive",
          title: "!font-semibold",
          description: "!text-muted-foreground",
        },
      }}
      {...props}
    />
  );
}

export { Toaster };
