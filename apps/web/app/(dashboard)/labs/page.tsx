import { PageHeader } from "@/components/page-header";
import { LabsSummary } from "@/components/labs/summary";
import { LabsTable } from "@/components/labs/labs-table";
import { LabUploadCard } from "@/components/labs/upload";

export const metadata = { title: "Labs" };

/**
 * Labs (Server Component shell). The interactive table + summary + upload are
 * client leaf components that read from TanStack Query (mock dataset by
 * default, real /api/labs when NEXT_PUBLIC_API_MOCK=0). URL-persisted
 * filters/sort via nuqs. Uploads run the ingest pipeline server-side and land
 * in the table via query invalidation.
 */
export default function LabsPage() {
  return (
    <div className="space-y-4">
      <PageHeader
        title="Labs"
        description="Analyte results grouped by panel, with reference-band trends and an inline verification queue."
      />
      <LabsSummary />
      <LabUploadCard />
      <LabsTable />
    </div>
  );
}
