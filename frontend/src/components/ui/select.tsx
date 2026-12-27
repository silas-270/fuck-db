import * as React from "react";
import { ChevronDown } from "lucide-react";

import { cn } from "@/lib/utils";

/** Auswahlfeld des Geräts in der Form der Eingabefelder */
function Select({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <div className="relative min-w-0">
      <select
        data-slot="select"
        className={cn(
          "h-12 w-full min-w-0 appearance-none truncate rounded-xl bg-field pr-9 pl-3.5 text-base outline-none focus-visible:ring-[3px] focus-visible:ring-ring sm:h-11 dark:scheme-dark",
          className,
        )}
        {...props}
      />
      <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-muted-foreground" />
    </div>
  );
}

export { Select };
