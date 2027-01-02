import { ChevronRight, Globe, Moon, PanelLeftClose, PanelLeftOpen, Sun } from "lucide-react";
import type { Language, NavModule, RunRecord, StagedImportReview, Workflow } from "../types";
import { tr } from "../i18n";

export type ThemeMode = "dark" | "light";

interface NavbarProps {
  language: Language;
  theme: ThemeMode;
  sidebarCollapsed: boolean;
  activeNav: NavModule;
  activeWorkflow: Workflow | null;
  activeRun: RunRecord | null;
  pendingImport: StagedImportReview | null;
  providerLabel: string;
  modelName: string;
  onToggleSidebar: () => void;
  onGoHome: () => void;
  onGoModule: (module: NavModule) => void;
  onGoSettings: () => void;
  onLanguageChange: (lang: Language) => void;
  onToggleTheme: () => void;
}

const MODULE_LABELS: Record<Language, Record<NavModule, string>> = {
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

export function Navbar({
  language,
  theme,
  sidebarCollapsed,
  activeNav,
  activeWorkflow,
  activeRun,
  pendingImport,
  providerLabel,
  modelName,
  onToggleSidebar,
  onGoHome,
  onGoModule,
  onGoSettings,
  onLanguageChange,
  onToggleTheme,
}: NavbarProps) {
  const moduleLabel = MODULE_LABELS[language][activeNav];

  const showWorkflowCrumb = activeNav === "new" && activeWorkflow !== null;
  const showRunCrumb = showWorkflowCrumb && activeRun !== null;
  const showImportCrumb = activeNav === "workflows" && pendingImport !== null;

  return (
    <header className="top-navbar">
      <div className="navbar-left">
        <button
          type="button"
          className="navbar-icon-btn"
          onClick={onToggleSidebar}
          aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!sidebarCollapsed}
          title={
            sidebarCollapsed
              ? tr(language, "Expand sidebar", "साइडबार खोलें", "साइडबार उघडा")
              : tr(language, "Collapse sidebar", "साइडबार छोटा करें", "साइडबार लहान करा")
          }
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen size={17} strokeWidth={1.75} />
          ) : (
            <PanelLeftClose size={17} strokeWidth={1.75} />
          )}
        </button>

        <nav className="breadcrumbs" aria-label="Breadcrumb">
        <button type="button" className="crumb-btn" onClick={onGoHome}>
          Worklet
        </button>

        <ChevronRight size={15} strokeWidth={1.75} className="crumb-sep" aria-hidden="true" />

        {showWorkflowCrumb || showImportCrumb ? (
          <button type="button" className="crumb-btn" onClick={() => onGoModule(activeNav)}>
            {moduleLabel}
          </button>
        ) : (
          <span className="crumb-current" aria-current="page">
            {moduleLabel}
          </span>
        )}

        {showWorkflowCrumb && activeWorkflow && (
          <>
            <ChevronRight size={15} strokeWidth={1.75} className="crumb-sep" aria-hidden="true" />
            {showRunCrumb ? (
              <span className="crumb-text">{activeWorkflow.name}</span>
            ) : (
              <span className="crumb-current" aria-current="page">
                {activeWorkflow.name}
                <span className="crumb-version mono">v{activeWorkflow.version}</span>
              </span>
            )}
          </>
        )}

        {showRunCrumb && activeRun && (
          <>
            <ChevronRight size={15} strokeWidth={1.75} className="crumb-sep" aria-hidden="true" />
            <span className="crumb-current mono" aria-current="page">
              {activeRun.run_id}
            </span>
          </>
        )}

        {showImportCrumb && pendingImport && (
          <>
            <ChevronRight size={15} strokeWidth={1.75} className="crumb-sep" aria-hidden="true" />
            <span className="crumb-current" aria-current="page">
              {tr(language, "Import review", "आयात समीक्षा", "आयात पुनरावलोकन")} · {pendingImport.manifest.name}
            </span>
          </>
        )}
      </nav>
      </div>

      <div className="navbar-right">
        <button
          type="button"
          className="navbar-model-pill"
          onClick={onGoSettings}
          title={tr(language, "Open model settings", "मॉडल सेटिंग्स खोलें", "मॉडेल सेटिंग्ज उघडा")}
        >
          <span className="navbar-dot" />
          <span>
            {providerLabel} / {modelName}
          </span>
        </button>

        <div className="navbar-lang-wrap" title={tr(language, "Language", "भाषा", "भाषा")}>
          <Globe size={15} strokeWidth={1.75} aria-hidden="true" />
          <select
            className="navbar-lang-select"
            aria-label={tr(language, "Language", "भाषा", "भाषा")}
            value={language}
            onChange={(e) => onLanguageChange(e.target.value as Language)}
          >
            <option value="en">English</option>
            <option value="hi">हिन्दी</option>
            <option value="mr">मराठी</option>
          </select>
        </div>

        <button
          type="button"
          className="navbar-icon-btn"
          onClick={onToggleTheme}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          title={
            theme === "dark"
              ? tr(language, "Switch to light mode", "लाइट मोड चालू करें", "लाइट मोड सुरू करा")
              : tr(language, "Switch to dark mode", "डार्क मोड चालू करें", "डार्क मोड सुरू करा")
          }
        >
          {theme === "dark" ? <Sun size={17} strokeWidth={1.75} /> : <Moon size={17} strokeWidth={1.75} />}
        </button>
      </div>
    </header>
  );
}
