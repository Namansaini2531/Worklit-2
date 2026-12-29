import { FolderKanban, LayoutGrid, PlusCircle, Settings } from "lucide-react";
import type { Language, NavModule } from "../types";

interface SidebarProps {
  active: NavModule;
  onSelect: (module: NavModule) => void;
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

function WorklitMark() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="5" stroke="#eceef2" strokeWidth="1.6" />
      <path d="M7 9l2.6 6L12 10.5L14.4 15L17 9" stroke="#d98c4a" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Sidebar({ active, onSelect, language, onLanguageChange }: SidebarProps) {
  const copy = LABELS[language];
  const items: Array<{ id: NavModule; Icon: typeof PlusCircle }> = [
    { id: "new", Icon: PlusCircle },
    { id: "workflows", Icon: FolderKanban },
    { id: "gallery", Icon: LayoutGrid },
    { id: "settings", Icon: Settings },
  ];

  return (
    <aside className="sidebar">
      <div className="brand-row">
        <WorklitMark />
        <span className="brand-name">Worklit</span>
        <span className="brand-engine mono">local</span>
      </div>

      <nav className="nav-list" aria-label="Primary navigation">
        {items.map(({ id, Icon }) => (
          <button
            key={id}
            type="button"
            className={`nav-item ${active === id ? "active" : ""}`}
            onClick={() => onSelect(id)}
          >
            <Icon size={16} strokeWidth={1.6} />
            <span>{copy[id]}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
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
        <div className="muted" style={{ fontSize: 11, paddingLeft: 4 }}>
          {language === "hi" ? "सिर्फ़ 127.0.0.1 पर चलता है" : "Bound to 127.0.0.1 only"}
        </div>
      </div>
    </aside>
  );
}
