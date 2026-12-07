import type { Metadata, Viewport } from "next";
// Rubik: freundlich-rund, gut lesbar; lokal gebündelt (Google Fonts ist beim Build nicht erreichbar)
import "@fontsource-variable/rubik";

import { Providers } from "@/components/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "plus20",
  description: "Verspätungen auf der eigenen Strecke erkennen und für die Entschädigung sammeln",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#1a1d26" },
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
