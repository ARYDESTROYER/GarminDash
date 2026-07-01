import { PageHeader } from "@/components/page-header";
import { SyncIndicator } from "@/components/today/sync-indicator";
import { TodayDashboard } from "@/components/today/today-dashboard";

export default function TodayPage() {
  return (
    <div className="space-y-4">
      <PageHeader
        title="Today"
        description="KPI snapshot, readiness, and the latest labs at a glance."
        actions={<SyncIndicator />}
      />
      <TodayDashboard />
    </div>
  );
}
