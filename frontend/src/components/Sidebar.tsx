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
  onLanguageChange: (lang: Language) => void;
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
};

function WorkletMark() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M7 9l2.6 6L12 10.5L14.4 15L17 9" stroke="var(--accent)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Sidebar({
  active,
  collapsed,
  onSelect,
  language,
  onLanguageChange,
}: SidebarProps) {
  const copy = LABELS[language];
  const isHi = language === "hi";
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
            <Icon size={16} strokeWidth={1.6} />
            <span className="nav-label" aria-hidden={collapsed}>
              {copy[id]}
            </span>
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div className="lang-switcher-slot">
          <button
            type="button"
            className="lang-compact-btn"
            onClick={() => onLanguageChange(language === "en" ? "hi" : "en")}
            title={isHi ? "Switch to English" : "हिन्दी में बदलें"}
            aria-label={isHi ? "Switch to English" : "Switch to Hindi"}
            aria-hidden={!collapsed}
            tabIndex={collapsed ? 0 : -1}
          >
            {language === "en" ? "EN" : "हिं"}
          </button>

          <div
            className="lang-toggle"
            role="group"
            aria-label="Language"
            aria-hidden={collapsed}
          >
            <button
              type="button"
              className={language === "en" ? "active" : ""}
              onClick={() => onLanguageChange("en")}
              tabIndex={collapsed ? -1 : 0}
            >
              English
            </button>
            <button
              type="button"
              className={language === "hi" ? "active" : ""}
              onClick={() => onLanguageChange("hi")}
              tabIndex={collapsed ? -1 : 0}
            >
              हिन्दी
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
}
