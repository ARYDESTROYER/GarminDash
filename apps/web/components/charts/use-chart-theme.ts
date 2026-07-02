"use client";

/**
 * Theme-reactive chart tokens. rechartsTheme() reads CSS custom properties at
 * call time, so a component that resolves it once (useMemo/module scope) keeps
 * stale colors after a light/dark switch. This hook re-reads the variables
 * whenever next-themes' resolvedTheme changes (the .dark class has already
 * been applied by the time the effect runs).
 */

import { useTheme } from "next-themes";
import * as React from "react";

import { rechartsTheme, type RechartsTheme } from "@/components/charts/theme";

export function useChartTheme(): RechartsTheme {
  const { resolvedTheme } = useTheme();
  const [theme, setTheme] = React.useState<RechartsTheme>(() =>
    rechartsTheme(),
  );

  React.useEffect(() => {
    setTheme(rechartsTheme());
  }, [resolvedTheme]);

  return theme;
}
