import { expect, test } from "@playwright/test";

/**
 * Lab report upload flow (mock mode: NEXT_PUBLIC_API_MOCK=1).
 *
 * lib/api.uploadLabReport simulates the ingest pipeline deterministically with
 * no network, so this covers: dropzone visible → file chosen → review panel
 * (report metadata, summary chips, per-panel rows) → uploaded rows landing in
 * the labs table via query invalidation → error paths (415 / 25 MB cap).
 */

test.describe("lab report upload", () => {
  test("dropzone → simulated upload → review panel → rows in table", async ({
    page,
  }) => {
    await page.goto("/labs");

    // Dropzone affordance renders with the format/size hint.
    const dropzone = page.getByTestId("lab-upload-dropzone");
    await expect(dropzone).toBeVisible();
    await expect(dropzone).toContainText("PDF or TXT, up to 25 MB");

    // Feed a PDF through the hidden input (drag-and-drop equivalent).
    await page.locator('input[type="file"]').setInputFiles({
      name: "quest-panel.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 mock quest lab report"),
    });

    // Review panel: report metadata + summary chips.
    const review = page.getByTestId("lab-upload-review");
    await expect(review).toBeVisible();
    await expect(review).toContainText("Quest Diagnostics");
    await expect(review).toContainText("quest-panel.pdf");
    await expect(review).toContainText("deterministic"); // parser
    await expect(review).toContainText("11 analytes");
    await expect(review).toContainText("10 coded");
    await expect(review).toContainText("3 need review");
    await expect(review).toContainText("2 unmatched lines");

    // Results grouped by panel with per-row badges + review reasons.
    await expect(review).toContainText("Thyroid");
    await expect(review).toContainText("Iron Studies");
    await expect(review).toContainText("TSH");
    await expect(review).toContainText("No LOINC match");
    await expect(review).toContainText("Low extraction confidence");

    // Coded rows are now in the labs table (labs query invalidated).
    await expect(
      page.getByRole("cell", { name: /TSH/ }).first(),
    ).toBeVisible();
    await expect(
      page.getByRole("cell", { name: /Cystatin C/ }).first(),
    ).toBeVisible();

    // Reset returns to the dropzone for another upload.
    await page.getByRole("button", { name: "Upload another" }).click();
    await expect(page.getByTestId("lab-upload-dropzone")).toBeVisible();
  });

  test("unsupported file type surfaces the 415 detail", async ({ page }) => {
    await page.goto("/labs");
    await page.locator('input[type="file"]').setInputFiles({
      name: "results.csv",
      mimeType: "text/csv",
      buffer: Buffer.from("analyte,value\nTSH,2.1"),
    });
    await expect(page.getByTestId("lab-upload-error")).toContainText(
      "unsupported file type",
    );
    // Dropzone stays available for a retry.
    await expect(page.getByTestId("lab-upload-dropzone")).toBeVisible();
  });

  test("oversize file is rejected client-side with the 25 MB detail", async ({
    page,
  }) => {
    await page.goto("/labs");
    await page.locator('input[type="file"]').setInputFiles({
      name: "huge-report.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.alloc(25 * 1024 * 1024 + 1, 0x20),
    });
    await expect(page.getByTestId("lab-upload-error")).toContainText(
      "25 MB limit",
    );
  });
});
