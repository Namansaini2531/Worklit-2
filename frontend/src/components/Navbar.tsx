import { ChevronRight, Moon, PanelLeftClose, PanelLeftOpen, Sun } from "lucide-react";
import type { Language, NavModule, RunRecord, StagedImportReview, Workflow } from "../types";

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
  onToggleTheme,
}: NavbarProps) {
  const isHi = language === "hi";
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
              ? isHi ? "साइडबार खोलें" : "Expand sidebar"
              : isHi ? "साइडबार छोटा करें" : "Collapse sidebar"
          }
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen size={15} strokeWidth={1.6} />
          ) : (
            <PanelLeftClose size={15} strokeWidth={1.6} />
          )}
        </button>

        <nav className="breadcrumbs" aria-label="Breadcrumb">
        <button type="button" className="crumb-btn" onClick={onGoHome}>
          Worklet
        </button>

        <ChevronRight size={14} strokeWidth={1.6} className="crumb-sep" aria-hidden="true" />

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
            <ChevronRight size={14} strokeWidth={1.6} className="crumb-sep" aria-hidden="true" />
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
            <ChevronRight size={14} strokeWidth={1.6} className="crumb-sep" aria-hidden="true" />
            <span className="crumb-current mono" aria-current="page">
              {activeRun.run_id}
            </span>
          </>
        )}

        {showImportCrumb && pendingImport && (
          <>
            <ChevronRight size={14} strokeWidth={1.6} className="crumb-sep" aria-hidden="true" />
            <span className="crumb-current" aria-current="page">
              {isHi ? "आयात समीक्षा" : "Import review"} · {pendingImport.manifest.name}
            </span>
          </>
        )}
      </nav>
      </div>

      <div className="navbar-right">
        <button
          type="button"
          className="navbar-model-pill mono"
          onClick={onGoSettings}
          title={isHi ? "मॉडल सेटिंग्स खोलें" : "Open model settings"}
        >
          <span className="navbar-dot" />
          <span>
            {providerLabel} / {modelName}
          </span>
        </button>

        <button
          type="button"
          className="navbar-icon-btn"
          onClick={onToggleTheme}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          title={
            theme === "dark"
              ? isHi ? "लाइट मोड चालू करें" : "Switch to light mode"
              : isHi ? "डार्क मोड चालू करें" : "Switch to dark mode"
          }
        >
          {theme === "dark" ? <Sun size={14} strokeWidth={1.6} /> : <Moon size={14} strokeWidth={1.6} />}
        </button>
      </div>
    </header>
  );
}
