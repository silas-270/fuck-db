"use client";

import { SWRConfig } from "swr";

import { fetcher } from "@/lib/api";
import { AuthGate } from "@/components/auth";
import { AppShell } from "@/components/app-shell";
import { Toaster } from "@/components/ui/sonner";
import { MockPanel } from "@/components/mock-panel";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <SWRConfig value={{ fetcher, revalidateOnFocus: true, shouldRetryOnError: false }}>
      <AuthGate>
        <AppShell>{children}</AppShell>
      </AuthGate>
      <Toaster position="bottom-right" />
      <MockPanel />
    </SWRConfig>
  );
}
