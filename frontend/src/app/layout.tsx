import type { Metadata, Viewport } from "next";
// Barlow: Beschilderungs-Anmutung; lokal gebündelt (Google Fonts ist beim Build nicht erreichbar)
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow/700.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";

import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "plus20",
  description: "Verspätungen auf der eigenen Strecke erkennen und für die Entschädigung sammeln",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#13294b" },
    { media: "(prefers-color-scheme: dark)", color: "#0a1528" },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="de" className="antialiased">
      <body className="min-h-dvh font-sans">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
