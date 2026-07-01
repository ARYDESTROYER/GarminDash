import { expect, test } from "@playwright/test";

/**
 * Minimal smoke test: visit each of the 8 dashboard routes and assert the
 * sidebar brand + the page heading render. Page agents extend this per view.
 */

const ROUTES: Array<{ path: string; heading: string }> = [
  { path: "/", heading: "Today" },
  { path: "/trends", heading: "Trends" },
  { path: "/sleep", heading: "Sleep" },
  { path: "/activity", heading: "Activity" },
  { path: "/labs", heading: "Labs" },
  { path: "/correlations", heading: "Correlations" },
  { path: "/chat", heading: "Chat" },
  { path: "/settings", heading: "Settings" },
];

for (const route of ROUTES) {
  test(`renders ${route.heading} (${route.path})`, async ({ page }) => {
    await page.goto(route.path);

    // Page heading renders.
    await expect(
      page.getByRole("heading", { level: 1, name: route.heading }),
    ).toBeVisible();

    // Sidebar brand renders (desktop viewport shows the persistent sidebar).
    await expect(page.getByText("GarminDash").first()).toBeVisible();
  });
}
