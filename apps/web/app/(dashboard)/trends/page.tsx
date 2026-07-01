import { ComingUp } from "@/components/coming-up";
import { PageHeader } from "@/components/page-header";

export const metadata = { title: "Trends" };

export default function TrendsPage() {
  return (
    <div>
      <PageHeader
        title="Trends"
        description="Dense multi-metric time-series with synced brushing."
      />
      <ComingUp feature="Trends" />
    </div>
  );
}
