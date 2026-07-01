import { PageHeader } from "@/components/page-header";
import { TrendsView } from "@/components/trends/trends-view";

export const metadata = { title: "Trends" };

export default function TrendsPage() {
  return (
    <div>
      <PageHeader
        title="Trends"
        description="Dense multi-metric time-series with synced brushing, LTTB downsampling, and min/max envelopes."
      />
      <TrendsView />
    </div>
  );
}
