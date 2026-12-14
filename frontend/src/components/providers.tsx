"use client";

import { usePathname } from "next/navigation";
import { SWRConfig } from "swr";

import { fetcher } from "@/lib/api";
import { AuthGate, isPublicPath } from "@/components/auth";
import { AppShell } from "@/components/app-shell";
import { Toaster } from "@/components/ui/sonner";
import { MockPanel } from "@/components/mock-panel";

export function Providers({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  return (
    <SWRConfig
      value={{ fetcher, revalidateOnFocus: true, shouldRetryOnError: false }}
    >
      <AuthGate>
        {isPublicPath(pathname) ? children : <AppShell>{children}</AppShell>}
      </AuthGate>
      <Toaster position="bottom-right" />
      <MockPanel />
    </SWRConfig>
  );
}
