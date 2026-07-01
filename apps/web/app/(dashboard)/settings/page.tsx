import { PageHeader } from "@/components/page-header";
import { AppearancePanel } from "@/components/settings/appearance-panel";
import { ConsentPanel } from "@/components/settings/consent-panel";
import { EgressPanel } from "@/components/settings/egress-panel";
import { ModelRegistryPanel } from "@/components/settings/model-registry-panel";
import { PrivacyExplainer } from "@/components/settings/privacy-explainer";
import { SyncPanel } from "@/components/settings/sync-panel";
import { ThemeToggle } from "@/components/theme-toggle";

export const metadata = { title: "Settings" };

/**
 * Settings — privacy control surface for GarminDash.
 *
 * Server Component shell; each panel is a "use client" leaf that reads its own
 * TanStack Query hook and renders its own loading / empty / error state, so the
 * page renders fully against the bundled mock dataset with no backend.
 */
export default function SettingsPage() {
  return (
    <div className="space-y-4">
      <PageHeader
        title="Settings"
        description="Consent, egress transparency, sync state, and appearance."
        actions={<ThemeToggle />}
      />

      <SyncPanel />

      <div className="grid gap-4 lg:grid-cols-2">
        <ConsentPanel />
        <ModelRegistryPanel />
      </div>

      <EgressPanel />

      <div className="grid gap-4 lg:grid-cols-2">
        <PrivacyExplainer />
        <AppearancePanel />
      </div>
    </div>
  );
}
