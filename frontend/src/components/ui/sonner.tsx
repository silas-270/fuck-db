"use client";

import { Toaster as Sonner, type ToasterProps } from "sonner";

/** Meldungen; die Farbe sitzt nur im Zeichen (grün = ok, rot = Fehler) */
function Toaster(props: ToasterProps) {
  return (
    <Sonner
      theme="system"
      className="toaster group"
      toastOptions={{
        classNames: {
          toast:
            "!rounded-xl !border-0 !bg-popover !text-popover-foreground !shadow-lg !font-sans",
          error: "[&_[data-icon]]:!text-destructive",
          success: "[&_[data-icon]]:!text-success",
          title: "!font-semibold",
          description: "!text-muted-foreground",
        },
      }}
      {...props}
    />
  );
}

export { Toaster };
