import { test } from "@playwright/test";

// Written to the git-ignored test-results dir so this is portable / CI-safe.
const SHOTS = "test-results/shots";

const PAGES: [string, string][] = [
  ["today", "/"],
  ["trends", "/trends"],
  ["sleep", "/sleep"],
  ["activity", "/activity"],
  ["labs", "/labs"],
  ["correlations", "/correlations"],
  ["chat", "/chat"],
  ["settings", "/settings"],
];

test.use({ viewport: { width: 1440, height: 900 } });

for (const [name, path] of PAGES) {
  test(`shot ${name}`, async ({ page }) => {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(1500); // let charts/queries settle
    await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: true });
  });
}
