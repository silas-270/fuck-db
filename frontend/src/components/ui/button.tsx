import * as React from "react";
import { Loader2 } from "lucide-react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

const OFF =
  "not-aria-busy:disabled:bg-foreground/7 not-aria-busy:disabled:text-muted-foreground/70";

const buttonVariants = cva(
  "relative inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl text-[0.9375rem] sm:text-sm font-semibold whitespace-nowrap transition-[background-color,color,transform] outline-none select-none active:translate-y-px focus-visible:ring-[3px] focus-visible:ring-ring disabled:pointer-events-none [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        // gesperrt: Farbe weg statt durchscheinend, sonst wird Gelb zu Braun
        default: `bg-primary text-primary-foreground hover:bg-primary/90 ${OFF}`,
        destructive: `bg-destructive text-white hover:bg-destructive/90 dark:text-sev-foreground ${OFF}`,
        // zweite Wahl neben einem farbigen Knopf: dieselbe Fläche wie secondary, kein Rahmen
        outline: `bg-secondary text-secondary-foreground hover:bg-secondary/80 ${OFF}`,
        secondary: `bg-secondary text-secondary-foreground hover:bg-secondary/80 ${OFF}`,
        ghost:
          "hover:bg-accent hover:text-accent-foreground disabled:opacity-35",
        signal: `bg-gelb text-gelb-foreground hover:bg-gelb/90 ${OFF}`,
        // KI: Nachtblau mit gelbem Zeichen, wie das Logo
        ai: "bg-tafel text-gelb hover:bg-tafel/80",
        link: "text-primary underline-offset-4 hover:underline",
      },
      size: {
        // Icons bringen rund 2 px Leerraum mit: links entsprechend weniger, damit beide Ränder gleich wirken
        default:
          "h-11 px-4 sm:h-10 has-[>svg:first-child]:pr-3 has-[>svg:first-child]:pl-2.5",
        sm: "h-10 px-3.5 sm:h-9 has-[>svg:first-child]:pr-2.5 has-[>svg:first-child]:pl-2",
        lg: "h-12 px-6 has-[>svg:first-child]:pr-4 has-[>svg:first-child]:pl-3.5",
        icon: "size-11 sm:size-10",
        // in Listenzeilen: auf dem Handy etwas kleiner
        "icon-row": "size-10",
        "icon-sm": "size-10 sm:size-9",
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
