import { cookies } from "next/headers";
import type { ReactNode } from "react";

import { AppSidebar } from "@/components/app-sidebar";
import { MobileTabBar } from "@/components/mobile-tab-bar";
import { ThemeToggle } from "@/components/theme-toggle";
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar";

/**
 * Dashboard shell (Server Component). Reads the sidebar_state cookie to seed
 * SidebarProvider's defaultOpen so the collapsed/expanded state has no flash on
 * load. Desktop: persistent sidebar. Mobile: off-canvas sheet + bottom tabs.
 */
export default async function DashboardLayout({
  children,
}: {
  children: ReactNode;
}) {
  const cookieStore = await cookies();
  const sidebarState = cookieStore.get("sidebar_state")?.value;
  const defaultOpen = sidebarState !== "false";

  return (
    <SidebarProvider defaultOpen={defaultOpen}>
      <AppSidebar />
      <SidebarInset>
        <header className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-border bg-background/80 px-3 backdrop-blur">
          <SidebarTrigger className="hidden md:inline-flex" />
          <SidebarTrigger className="md:hidden" />
          <span className="text-sm font-semibold tracking-tight">
            GarminDash
          </span>
          <div className="ml-auto flex items-center gap-1">
            <ThemeToggle />
          </div>
        </header>
        <div className="flex-1 px-4 pb-20 pt-4 md:px-6 md:pb-8">
          {children}
        </div>
        <MobileTabBar />
      </SidebarInset>
    </SidebarProvider>
  );
}
