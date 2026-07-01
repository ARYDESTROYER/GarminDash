import { CorrelationExplorer } from "@/components/correlations/explorer";
import { PageHeader } from "@/components/page-header";

export const metadata = { title: "Correlations" };

export default function CorrelationsPage() {
  return (
    <div>
      <PageHeader
        title="Correlations"
        description="On-device n-of-1 correlation explorer — Spearman, Pearson, R², 95% CI, and lagged cross-correlation. Nothing leaves your browser."
      />
      <CorrelationExplorer />
    </div>
  );
}
