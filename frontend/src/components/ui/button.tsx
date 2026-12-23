import * as React from "react";
import { Loader2 } from "lucide-react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "relative inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg text-sm font-semibold whitespace-nowrap transition-[background-color,color,border-color,transform] outline-none select-none active:translate-y-px focus-visible:ring-[3px] focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-45 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/90",
        destructive: "bg-destructive text-white hover:bg-destructive/90",
        outline:
          "border border-input bg-card hover:bg-accent dark:bg-accent dark:hover:bg-secondary",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-secondary/80",
        ghost: "hover:bg-accent hover:text-accent-foreground",
        signal: "bg-gelb text-gelb-foreground hover:bg-gelb/90",
        // KI: der einzige Verlauf der Seite, damit er sofort als solcher zu erkennen ist
        ai: "bg-linear-to-br from-[oklch(0.62_0.17_250)] via-[oklch(0.58_0.22_295)] to-[oklch(0.66_0.22_350)] text-white shadow-[0_0_14px_oklch(0.58_0.22_295/45%)] transition-[filter,box-shadow,transform] hover:shadow-[0_0_20px_oklch(0.58_0.22_295/70%)] hover:brightness-110",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: {
        // Icons bringen rund 2 px Leerraum mit: links entsprechend weniger, damit beide Ränder gleich wirken
        default:
          "h-10 px-4 has-[>svg:first-child]:pr-3 has-[>svg:first-child]:pl-2.5",
        sm: "h-8 px-3 has-[>svg:first-child]:pr-2.5 has-[>svg:first-child]:pl-2",
        lg: "h-11 px-6 has-[>svg:first-child]:pr-4 has-[>svg:first-child]:pl-3.5",
        icon: "size-10",
        // in Listenzeilen: auf dem Handy etwas kleiner
        "icon-row": "size-9 sm:size-10",
        "icon-sm": "size-8",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

/** Text nach Versalhöhe zentrieren (trim-caps), Elemente wie Icons bleiben, wie sie sind */
function layout(children: React.ReactNode, hidden = false) {
  const out: React.ReactNode[] = [];
  let text = "";
  const flush = () => {
    if (text.trim())
      out.push(
        <span
          key={`text-${out.length}`}
          className={cn("trim-caps min-w-0", hidden && "opacity-0")}
        >
          {text}
        </span>,
      );
    text = "";
  };
  for (const child of React.Children.toArray(children)) {
    if (typeof child === "string" || typeof child === "number") text += child;
    else {
      flush();
      out.push(child);
    }
  }
  flush();
  return out;
}

/** Beschäftigt: Der Kringel ersetzt das Icon oder liegt über dem Text. Die Breite bleibt gleich. */
function busyLayout(children: React.ReactNode) {
  const [first, ...rest] = React.Children.toArray(children);
  if (React.isValidElement(first))
    return [<Loader2 key="busy" className="animate-spin" />, ...layout(rest)];
  return [
    ...layout(children, true),
    <Loader2 key="busy" className="absolute inset-0 m-auto animate-spin" />,
  ];
}

/** Knopf. Ein Icon steht als erstes Kind vor dem Text. */
function Button({
  className,
  variant,
  size,
  asChild = false,
  busy = false,
  disabled,
  children,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean;
    /** Aktion läuft: Kringel zeigen und sperren */
    busy?: boolean;
  }) {
  const shared = {
    "data-slot": "button",
    className: cn(buttonVariants({ variant, size, className })),
    ...props,
  };
  if (asChild) {
    const child = React.Children.only(
      children,
    ) as React.ReactElement<React.PropsWithChildren>;
    return (
      <Slot.Root {...shared}>
        {React.cloneElement(child, undefined, ...layout(child.props.children))}
      </Slot.Root>
    );
  }
  return (
    <button {...shared} disabled={disabled || busy} aria-busy={busy || undefined}>
      {busy ? busyLayout(children) : layout(children)}
    </button>
  );
}

export { Button, buttonVariants };
