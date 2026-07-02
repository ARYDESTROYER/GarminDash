import type { Metadata, Viewport } from "next";

import { ThemeProvider } from "@/components/theme-provider";
import { QueryProvider } from "@/app/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "GarminDash",
    template: "%s · GarminDash",
  },
  description:
    "Local-first personal health dashboard unifying Garmin metrics and lab results.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#0a0e12" },
    { media: "(prefers-color-scheme: light)", color: "#f8fafb" },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-svh antialiased">
        {/* Dark-first default, but "System" in Settings is a real option. */}
        <ThemeProvider
          attribute="class"
          defaultTheme="dark"
          enableSystem
          disableTransitionOnChange
        >
          <QueryProvider>{children}</QueryProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
