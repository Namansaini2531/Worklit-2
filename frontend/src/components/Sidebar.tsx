import {
  FolderKanban,
  LayoutGrid,
  PlusCircle,
  Settings,
  Zap,
} from "lucide-react";
import type { Language, NavModule } from "../types";

interface SidebarProps {
  active: NavModule;
  collapsed: boolean;
  onSelect: (module: NavModule) => void;
  language: Language;
}

const LABELS: Record<Language, Record<NavModule, string>> = {
  en: {
    new: "New workflow",
    workflows: "My workflows",
    triggers: "Triggers",
    gallery: "Gallery",
    settings: "Settings",
  },
  hi: {
    new: "नया वर्कफ़्लो",
    workflows: "मेरे वर्कफ़्लो",
    triggers: "ट्रिगर",
    gallery: "गैलरी",
    settings: "सेटिंग्स",
  },
  mr: {
    new: "नवीन वर्कफ्लो",
    workflows: "माझे वर्कफ्लो",
    triggers: "ट्रिगर",
    gallery: "गॅलरी",
    settings: "सेटिंग्ज",
  },
};

function WorkletMark() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect
        x="2.5"
        y="2.5"
        width="19"
        height="19"
        rx="6"
        fill="var(--accent-soft)"
        stroke="var(--border-strong)"
        strokeWidth="1.4"
      />
      <path
        d="M6.8 9.2L9.4 15L12 10.4L14.6 15L17.2 9.2"
        stroke="var(--accent)"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function Sidebar({
  active,
  collapsed,
  onSelect,
  language,
}: SidebarProps) {
  const copy = LABELS[language];
  const items: Array<{ id: NavModule; Icon: typeof PlusCircle }> = [
    { id: "new", Icon: PlusCircle },
    { id: "workflows", Icon: FolderKanban },
    { id: "triggers", Icon: Zap },
    { id: "gallery", Icon: LayoutGrid },
    { id: "settings", Icon: Settings },
  ];

  return (
    <aside className={`sidebar ${collapsed ? "collapsed" : ""}`}>
      <div className="brand-row">
        <div className="brand-identity" title="Worklet">
          <WorkletMark />
          <span className="brand-name" aria-hidden={collapsed}>
            Worklet
          </span>
        </div>
      </div>

      <nav className="nav-list" aria-label="Primary navigation">
        {items.map(({ id, Icon }) => (
          <button
            key={id}
            type="button"
            className={`nav-item ${active === id ? "active" : ""}`}
            onClick={() => onSelect(id)}
            title={collapsed ? copy[id] : undefined}
            aria-label={copy[id]}
          >
            <Icon size={18} strokeWidth={1.75} />
            <span className="nav-label" aria-hidden={collapsed}>
              {copy[id]}
            </span>
          </button>
        ))}
      </nav>
    </aside>
  );
}
