import { ComingUp } from "@/components/coming-up";
import { PageHeader } from "@/components/page-header";

export default function TodayPage() {
  return (
    <div>
      <PageHeader
        title="Today"
        description="KPI snapshot, readiness, and the latest labs at a glance."
      />
      <ComingUp feature="Today" />
    </div>
  );
}
