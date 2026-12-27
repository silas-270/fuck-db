"use client";

import { Toaster as Sonner, type ToasterProps } from "sonner";

/** Meldungen; die Farbe sitzt nur im Zeichen (grün = ok, rot = Fehler) */
function Toaster(props: ToasterProps) {
  return (
    <Sonner
      theme="system"
      className="toaster group"
      mobileOffset={{ top: "calc(0.625rem + env(safe-area-inset-top))" }}
      toastOptions={{
        classNames: {
          toast:
            // Handy: nur so breit wie der Text und rechts in der Kopfzeile: Logo und Zurück-Pfeil bleiben frei
            "max-sm:!right-8 max-sm:!left-auto max-sm:!w-fit max-sm:!max-w-[calc(100vw-7.5rem)] max-sm:!px-4 max-sm:!py-3 !rounded-xl !border-0 !bg-popover !text-popover-foreground !shadow-lg !font-sans",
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
