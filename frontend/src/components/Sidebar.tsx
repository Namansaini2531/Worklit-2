import {
  FolderKanban,
  LayoutGrid,
  PanelLeftClose,
  PanelLeftOpen,
  PlusCircle,
  Settings,
} from "lucide-react";
import type { Language, NavModule } from "../types";

interface SidebarProps {
  active: NavModule;
  collapsed: boolean;
  onSelect: (module: NavModule) => void;
  onToggleCollapse: () => void;
  language: Language;
  onLanguageChange: (lang: Language) => void;
}

const LABELS: Record<Language, Record<NavModule, string>> = {
  en: {
    new: "New workflow",
    workflows: "My workflows",
    gallery: "Gallery",
    settings: "Settings",
  },
  hi: {
    new: "नया वर्कफ़्लो",
    workflows: "मेरे वर्कफ़्लो",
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
  onToggleCollapse,
  language,
  onLanguageChange,
}: SidebarProps) {
  const copy = LABELS[language];
  const isHi = language === "hi";
  const items: Array<{ id: NavModule; Icon: typeof PlusCircle }> = [
    { id: "new", Icon: PlusCircle },
    { id: "workflows", Icon: FolderKanban },
    { id: "gallery", Icon: LayoutGrid },
    { id: "settings", Icon: Settings },
  ];

  return (
    <aside className={`sidebar ${collapsed ? "collapsed" : ""}`}>
      <div className="brand-row">
        <div className="brand-identity" title="Worklet">
          <WorkletMark />
          {!collapsed && <span className="brand-name">Worklet</span>}
        </div>
        <button
          type="button"
          className="sidebar-toggle-btn"
          onClick={onToggleCollapse}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
          title={
            collapsed
              ? isHi ? "साइडबार खोलें" : "Expand sidebar"
              : isHi ? "साइडबार छोटा करें" : "Collapse sidebar"
          }
        >
          {collapsed ? (
            <PanelLeftOpen size={15} strokeWidth={1.6} />
          ) : (
            <PanelLeftClose size={15} strokeWidth={1.6} />
          )}
        </button>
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
            {!collapsed && <span>{copy[id]}</span>}
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
        {collapsed ? (
          <button
            type="button"
            className="lang-compact-btn"
            onClick={() => onLanguageChange(language === "en" ? "hi" : "en")}
            title={isHi ? "Switch to English" : "हिन्दी में बदलें"}
            aria-label={isHi ? "Switch to English" : "Switch to Hindi"}
          >
            {language === "en" ? "EN" : "हिं"}
          </button>
        ) : (
          <div className="lang-toggle" role="group" aria-label="Language">
            <button
              type="button"
              className={language === "en" ? "active" : ""}
              onClick={() => onLanguageChange("en")}
            >
              English
            </button>
            <button
              type="button"
              className={language === "hi" ? "active" : ""}
              onClick={() => onLanguageChange("hi")}
            >
              हिन्दी
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}
