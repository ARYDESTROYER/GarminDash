import {
  Activity,
  BedDouble,
  FlaskConical,
  LayoutDashboard,
  LineChart,
  MessageSquare,
  MoreHorizontal,
  Settings,
  Waypoints,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  title: string;
  href: string;
  icon: LucideIcon;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

/** Sidebar groups per ARCHITECTURE.md §9.2. */
export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Overview",
    items: [{ title: "Today", href: "/", icon: LayoutDashboard }],
  },
  {
    label: "Metrics",
    items: [
      { title: "Trends", href: "/trends", icon: LineChart },
      { title: "Sleep", href: "/sleep", icon: BedDouble },
      { title: "Activity", href: "/activity", icon: Activity },
    ],
  },
  {
    label: "Lab & Insights",
    items: [
      { title: "Labs", href: "/labs", icon: FlaskConical },
      { title: "Correlations", href: "/correlations", icon: Waypoints },
    ],
  },
];

/** Footer nav (Chat + Settings) rendered in SidebarFooter. */
export const NAV_FOOTER: NavItem[] = [
  { title: "Chat", href: "/chat", icon: MessageSquare },
  { title: "Settings", href: "/settings", icon: Settings },
];

/** Mobile bottom tab bar — limited to 5 items (Today, Trends, Labs, Chat, More). */
export const MOBILE_TABS: NavItem[] = [
  { title: "Today", href: "/", icon: LayoutDashboard },
  { title: "Trends", href: "/trends", icon: LineChart },
  { title: "Labs", href: "/labs", icon: FlaskConical },
  { title: "Chat", href: "/chat", icon: MessageSquare },
  { title: "More", href: "/settings", icon: MoreHorizontal },
];

/** Flat list of every top-level route (used by e2e smoke test). */
export const ALL_ROUTES: NavItem[] = [
  ...NAV_GROUPS.flatMap((g) => g.items),
  ...NAV_FOOTER,
];
