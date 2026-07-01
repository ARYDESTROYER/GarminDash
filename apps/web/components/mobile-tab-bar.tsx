"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { MOBILE_TABS } from "@/lib/nav";
import { cn } from "@/lib/utils";

function isActivePath(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** Bottom tab bar (mobile only, 5 items). Hidden on md+ where the sidebar shows. */
export function MobileTabBar() {
  const pathname = usePathname();

  return (
    <nav
      aria-label="Primary"
      className="fixed inset-x-0 bottom-0 z-30 flex h-14 items-stretch border-t border-border bg-card md:hidden"
    >
      {MOBILE_TABS.map((tab) => {
        const Icon = tab.icon;
        const active = isActivePath(pathname, tab.href);
        return (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium transition-colors",
              active
                ? "text-primary"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <Icon className="size-5" />
            <span>{tab.title}</span>
          </Link>
        );
      })}
    </nav>
  );
}
