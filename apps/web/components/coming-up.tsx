import { Construction } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/** Placeholder card shown on scaffolded pages before feature agents fill them. */
export function ComingUp({ feature }: { feature: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Construction className="size-4 text-status-warning" />
          Coming up
        </CardTitle>
      </CardHeader>
      <CardContent>
        <p className="text-sm text-muted-foreground">
          The {feature} view is scaffolded and will be implemented next. Design
          system, navigation, data layer, and mock dataset are wired.
        </p>
      </CardContent>
    </Card>
  );
}
