import { PageHeader } from "@/components/page-header";
import { ActivityContent } from "@/components/activity/ActivityContent";

export const metadata = { title: "Activity" };

export default function ActivityPage() {
  return (
    <div>
      <PageHeader
        title="Activity"
        description="Steps, daily streams, training load, ACWR, and intensity minutes."
      />
      <ActivityContent />
    </div>
  );
}
