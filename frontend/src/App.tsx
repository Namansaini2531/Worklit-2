import { useEffect, useRef, useState } from "react";
import { api, openRunSocket } from "./api";
import { pickLocalizedMessage, pickPlanText } from "./i18n";
import { GalleryView } from "./components/GalleryView";
import { MyWorkflowsView } from "./components/MyWorkflowsView";
import { Navbar, type ThemeMode } from "./components/Navbar";
import { NewWorkflowView } from "./components/NewWorkflowView";
import { SettingsView } from "./components/SettingsView";
import { Sidebar } from "./components/Sidebar";
import { TriggersView } from "./components/TriggersView";
import type {
  AppSettings,
  CatalogueStepSpec,
  ChatMessage,
  JournalEntry,
  Language,
  NavModule,
  ProviderStatus,
  RunRecord,
  SavedWorkflowMeta,
  StagedImportReview,
  SystemProfile,
  TemplateSummary,
  TriggerRecord,
  Workflow,
  WorkflowDiff,
} from "./types";

const DEFAULT_SETTINGS: AppSettings = {
  provider: "gemini",
  model: "gemini-2.5-flash",
  base_url: "",
  model_routes: [{ provider: "gemini", model: "gemini-2.5-flash", base_url: "" }],
  allowed_folders: [],
  default_browser: "auto",
  browser_mode: "auto",
  language: "en",
  local_only: false,
};

export function App() {
  const [nav, setNav] = useState<NavModule>("new");
  const [theme, setTheme] = useState<ThemeMode>(() =>
    typeof window !== "undefined" && window.localStorage.getItem("worklet-theme") === "light" ? "light" : "dark"
  );
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() =>
    typeof window !== "undefined" && window.localStorage.getItem("worklet-sidebar-collapsed") === "1"
  );
  const [settings, setSettings] = useState<AppSettings>(DEFAULT_SETTINGS);
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [catalogue, setCatalogue] = useState<CatalogueStepSpec[]>([]);
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [workflows, setWorkflows] = useState<SavedWorkflowMeta[]>([]);
  const [triggers, setTriggers] = useState<TriggerRecord[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);

  const [activeWorkflow, setActiveWorkflow] = useState<Workflow | null>(null);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [latestDiff, setLatestDiff] = useState<WorkflowDiff | null>(null);
  const [activeRun, setActiveRun] = useState<RunRecord | null>(null);
  const [logEntries, setLogEntries] = useState<JournalEntry[]>([]);
  const [planning, setPlanning] = useState(false);
  const [pendingImport, setPendingImport] = useState<StagedImportReview | null>(null);
  const [systemProfile, setSystemProfile] = useState<SystemProfile | null>(null);
  const [banner, setBanner] = useState<{ kind: "info" | "error" | "success"; text: string } | null>(null);
  const socketRef = useRef<WebSocket | null>(null);

  const flash = (kind: "info" | "error" | "success", text: string) => {
    setBanner({ kind, text });
  };

  const refreshAll = async () => {
    try {
      const [s, p, c, t, w, r, prof, tr] = await Promise.all([
        api.getSettings(),
        api.providerStatus(),
        api.catalogue(),
        api.templates(),
        api.listWorkflows(),
        api.listRuns(),
        api.getSystemProfile(),
        api.listTriggers(),
      ]);
      setSettings(s);
      setProviders(p.providers);
      setCatalogue(c.steps);
      setTemplates(t.templates);
      setWorkflows(w.workflows);
      setRuns(r.runs);
      setSystemProfile(prof);
      setTriggers(tr.triggers);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Failed to connect to local Worklet server.");
    }
  };

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("worklet-theme", theme);
  }, [theme]);

  useEffect(() => {
    window.localStorage.setItem("worklet-sidebar-collapsed", sidebarCollapsed ? "1" : "0");
  }, [sidebarCollapsed]);

  useEffect(() => {
    document.documentElement.lang = settings.language;
  }, [settings.language]);

  useEffect(() => {
    void refreshAll();
    return () => {
      socketRef.current?.close();
    };
  }, []);

  const pushMsg = (msg: Omit<ChatMessage, "id">) => {
    setChatMessages((prev) => [...prev, { ...msg, id: `${Date.now()}-${prev.length}` }]);
  };

  const subscribeRun = (runId: string) => {
    socketRef.current?.close();
    socketRef.current = openRunSocket(runId, (ev) => {
      if (ev.type === "snapshot" && ev.run) {
        const snap = ev.run as RunRecord;
        setActiveRun(snap);
        if (snap.entries) setLogEntries(snap.entries);
        return;
      }
      if (ev.type === "step_started") {
        const sid = String(ev.step_id);
        setActiveRun((prev) =>
          prev ? { ...prev, status: "running", step_statuses: { ...prev.step_statuses, [sid]: "running" } } : prev
        );
      } else if (ev.type === "step_completed") {
        const sid = String(ev.step_id);
        setActiveRun((prev) =>
          prev ? { ...prev, step_statuses: { ...prev.step_statuses, [sid]: "ok" } } : prev
        );
        void api.getRun(runId).then((r) => {
          setActiveRun(r);
          if (r.entries) setLogEntries(r.entries);
        });
      } else if (ev.type === "approval_required") {
        setActiveRun((prev) =>
          prev
            ? {
                ...prev,
                status: "waiting_approval",
                pending_approval: ev.approval as RunRecord["pending_approval"],
              }
            : prev
        );
      } else if (ev.type === "step_blocked" || ev.type === "run_finished" || ev.type === "step_skipped") {
        void api.getRun(runId).then((r) => {
          setActiveRun(r);
          if (r.entries) setLogEntries(r.entries);
        });
        void api.listRuns().then((res) => setRuns(res.runs));
      }
    });
  };

  const handleLanguageChange = async (lang: Language) => {
    setSettings((prev) => ({ ...prev, language: lang }));
    try {
      await api.updateSettings({ language: lang });
    } catch {
      // keep local switch responsive
    }
  };

  const handleLoadTemplate = async (templateId: string) => {
    try {
      const res = await api.getTemplate(templateId);
      setActiveWorkflow(res.workflow);
      setLatestDiff(null);
      setActiveRun(null);
      setLogEntries([]);
      setChatMessages([
        {
          id: "tpl-load",
          role: "assistant",
          text: pickPlanText(res, settings.language),
        },
      ]);
      setNav("new");
      setBanner(null);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Could not load template.");
    }
  };

  const handlePlanPrompt = async (prompt: string) => {
    setPlanning(true);
    setBanner(null);
    try {
      const res = await api.planWorkflow(prompt, settings.language);
      setActiveWorkflow(res.workflow);
      setLatestDiff(null);
      setChatMessages([
        { id: "u1", role: "user", text: prompt },
        {
          id: "a1",
          role: "assistant",
          text: pickPlanText(res, settings.language),
          repaired: res.repaired,
        },
      ]);
    } catch (err) {
      flash(
        "error",
        err instanceof Error
          ? err.message
          : "Model could not generate a draft. Try a ready template."
      );
    } finally {
      setPlanning(false);
    }
  };

  const handleChatEdit = async (instruction: string) => {
    if (!activeWorkflow) return;
    setPlanning(true);
    pushMsg({ role: "user", text: instruction });
    try {
      // Ensure workflow exists in store before server-side chat-edit.
      await api.saveWorkflow(activeWorkflow);
      const res = await api.chatEdit(activeWorkflow.id, instruction, settings.language);
      setActiveWorkflow(res.workflow);
      setLatestDiff(res.diff);
      pushMsg({
        role: "assistant",
        text: settings.language === "hi" ? res.plan_hi : res.plan_en,
        repaired: res.repaired,
        diff: res.diff,
      });
    } catch (err) {
      pushMsg({
        role: "system",
        text: err instanceof Error ? err.message : "Edit failed.",
      });
    } finally {
      setPlanning(false);
    }
  };

  const handleManualEdit = async (op: Record<string, unknown>) => {
    if (!activeWorkflow) return;
    try {
      await api.saveWorkflow(activeWorkflow);
      const res = await api.manualEdit(activeWorkflow.id, op, true);
      setActiveWorkflow(res.workflow);
      setLatestDiff(res.diff);
      setWorkflows((await api.listWorkflows()).workflows);
      pushMsg({
        role: "assistant",
        text: `Updated manually (v${res.diff.from_version} → v${res.diff.to_version}).`,
        diff: res.diff,
      });
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Manual edit rejected.");
    }
  };

  const handleSaveWorkflow = async () => {
    if (!activeWorkflow) return;
    try {
      const res = await api.saveWorkflow(activeWorkflow);
      setActiveWorkflow(res.workflow);
      setWorkflows((await api.listWorkflows()).workflows);
      flash("success", `Saved ${res.workflow.name} v${res.workflow.version}.`);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Save failed.");
    }
  };

  const handleRunWorkflow = async (dryRun: boolean, roleBindings: Record<string, string>, rollNo: string) => {
    if (!activeWorkflow) return;
    setBanner(null);
    try {
      const started = await api.startRun({
        workflow: activeWorkflow,
        role_bindings: roleBindings,
        dry_run: dryRun,
        roll_no: rollNo,
      });
      setActiveRun(started);
      setLogEntries([]);
      subscribeRun(started.run_id);
      void api.listRuns().then((r) => setRuns(r.runs));
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Run refused.");
    }
  };

  const handleApprove = async (approvalId: string, approved: boolean) => {
    if (!activeRun) return;
    try {
      await api.approveRun(activeRun.run_id, approvalId, approved);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Approval failed.");
    }
  };

  const handleResume = async (continueRun: boolean) => {
    if (!activeRun) return;
    try {
      await api.resumeRun(activeRun.run_id, continueRun);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Could not resume run.");
    }
  };

  const handleWatch = async () => {
    if (!activeRun) return;
    try {
      await api.watchRun(activeRun.run_id);
      flash("info", "Watch requested — Edge opens at the next step boundary.");
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Watch request failed.");
    }
  };

  const handleUndo = async (runId?: string) => {
    const id = runId ?? activeRun?.run_id;
    if (!id) return;
    try {
      const res = await api.undoRun(id);
      const notice = res.irreversible_notices.length
        ? ` Notice: ${res.irreversible_notices[0]}`
        : "";
      flash(
        "success",
        `Undo complete — restored ${res.restored.length}, trashed ${res.trashed_created.length}, conflicts ${res.skipped_conflicts.length}.${notice}`
      );
      if (activeRun?.run_id === id) {
        const refreshed = await api.getRun(id);
        setActiveRun(refreshed);
        if (refreshed.entries) setLogEntries(refreshed.entries);
      }
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Undo failed.");
    }
  };

  const handleOpenRunLog = async (runId: string) => {
    try {
      const log = await api.getRunLog(runId, settings.language);
      setLogEntries(log.entries);
      if (!activeWorkflow) {
        const runMeta = runs.find((r) => r.run_id === runId);
        if (runMeta) {
          const wfRes = await api.getWorkflow(runMeta.workflow_id);
          setActiveWorkflow(wfRes.workflow);
          setChatMessages([{ id: "log-ctx", role: "assistant", text: pickPlanText(wfRes, settings.language) }]);
        }
      }
      setNav("new");
      flash("info", `Loaded ${log.entries.length} log entries for ${runId}.`);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Could not load log.");
    }
  };

  const handleEditSaved = async (id: string) => {
    try {
      const res = await api.getWorkflow(id);
      setActiveWorkflow(res.workflow);
      setLatestDiff(null);
      setChatMessages([
        {
          id: `edit-${id}`,
          role: "assistant",
          text: pickPlanText(res, settings.language),
        },
      ]);
      setNav("new");
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Failed to load workflow.");
    }
  };

  const handleSaveSettings = async (patch: Partial<AppSettings>) => {
    try {
      const updated = await api.updateSettings(patch);
      setSettings(updated);
      setProviders((await api.providerStatus()).providers);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Settings update failed.");
    }
  };

  const handleExportWorkflow = async (id?: string) => {
    const targetId = id ?? activeWorkflow?.id;
    if (!targetId) return;
    try {
      await api.exportKitbag(targetId);
      flash("success", `Exported ${targetId}.worklet.`);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Export failed.");
    }
  };

  const handleStageImport = async (file: File) => {
    try {
      const review = await api.stageImportKitbag(file);
      setPendingImport(review);
      setNav("workflows");
      flash("info", `Verified checksums for ${review.manifest.name}. Review permissions before installing.`);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Package refused.");
    }
  };

  const handleCommitImport = async (bindings: Record<string, string>) => {
    if (!pendingImport) return;
    try {
      const res = await api.commitImportKitbag(pendingImport.stage_id, true, bindings);
      setPendingImport(null);
      setWorkflows((await api.listWorkflows()).workflows);
      flash("success", `Installed ${res.workflow.name} v${res.workflow.version}.`);
    } catch (err) {
      flash("error", err instanceof Error ? err.message : "Install failed.");
    }
  };

  const handleCancelImport = async () => {
    if (!pendingImport) return;
    try {
      await api.cancelImportKitbag(pendingImport.stage_id);
    } finally {
      setPendingImport(null);
      flash("info", "Import cancelled (no files installed).");
    }
  };

  const exitViewer = () => {
    socketRef.current?.close();
    socketRef.current = null;
    setActiveWorkflow(null);
    setChatMessages([]);
    setActiveRun(null);
    setLogEntries([]);
    setLatestDiff(null);
  };

  return (
    <div className={`app-shell ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <Sidebar
        active={nav}
        collapsed={sidebarCollapsed}
        onSelect={(module) => {
          setNav(module);
          if (module === "new") {
            exitViewer();
          }
        }}
        language={settings.language}
      />

      <main className="main-area">
        <Navbar
          language={settings.language}
          theme={theme}
          sidebarCollapsed={sidebarCollapsed}
          activeNav={nav}
          activeWorkflow={activeWorkflow}
          activeRun={activeRun}
          pendingImport={pendingImport}
          providerLabel={settings.provider}
          modelName={settings.model}
          onToggleSidebar={() => setSidebarCollapsed((prev) => !prev)}
          onGoHome={() => {
            setNav("new");
            exitViewer();
          }}
          onGoModule={(module) => {
            setNav(module);
            if (module === "new") {
              exitViewer();
            }
          }}
          onGoSettings={() => setNav("settings")}
          onLanguageChange={(lang) => void handleLanguageChange(lang)}
          onToggleTheme={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
        />
        {banner && (
          <div style={{ padding: "12px 24px 0" }}>
            <div className={`inline-banner ${banner.kind}`}>
              <span>{banner.text}</span>
              <button type="button" className="btn btn-sm btn-quiet" onClick={() => setBanner(null)}>
                Dismiss
              </button>
            </div>
          </div>
        )}

        <div
          key={nav === "new" ? (activeWorkflow ? "new:draft" : "new:home") : nav}
          className="view-stage"
        >
        {nav === "new" && (
          <NewWorkflowView
            language={settings.language}
            templates={templates}
            recentRuns={runs}
            activeWorkflow={activeWorkflow}
            chatMessages={chatMessages}
            catalogue={catalogue}
            activeRun={activeRun}
            logEntries={logEntries}
            latestDiff={latestDiff}
            allowedFolders={settings.allowed_folders}
            localOnly={settings.local_only}
            planning={planning}
            providerLabel={settings.provider}
            modelName={settings.model}
            onOpenSettings={() => setNav("settings")}
            onPlanPrompt={handlePlanPrompt}
            onChatEdit={handleChatEdit}
            onLoadTemplate={handleLoadTemplate}
            onResetDraft={exitViewer}
            onSaveWorkflow={handleSaveWorkflow}
            onRunWorkflow={handleRunWorkflow}
            onApprove={handleApprove}
            onResume={handleResume}
            onWatch={handleWatch}
            onUndo={() => handleUndo()}
            onExportNotice={() => void handleExportWorkflow()}
            onManualEdit={handleManualEdit}
            onOpenRunLog={handleOpenRunLog}
          />
        )}

        {nav === "workflows" && (
          <MyWorkflowsView
            language={settings.language}
            workflows={workflows}
            runs={runs}
            allowedFolders={settings.allowed_folders}
            pendingImport={pendingImport}
            onEdit={handleEditSaved}
            onRun={handleEditSaved}
            onDelete={async (id) => {
              await api.deleteWorkflow(id);
              setWorkflows((await api.listWorkflows()).workflows);
              flash("info", `Deleted ${id}.`);
            }}
            onViewLog={handleOpenRunLog}
            onUndoRun={(runId) => handleUndo(runId)}
            onExport={(id) => handleExportWorkflow(id)}
            onStageImport={handleStageImport}
            onCommitImport={handleCommitImport}
            onCancelImport={handleCancelImport}
          />
        )}

        {nav === "triggers" && (
          <TriggersView
            language={settings.language}
            triggers={triggers}
            workflows={workflows}
            allowedFolders={settings.allowed_folders}
            onCreate={async (payload) => {
              try {
                const res = await api.createTrigger(payload);
                setTriggers((await api.listTriggers()).triggers);
                flash("success", `Created trigger '${res.trigger.name}' (paused by default).`);
              } catch (err) {
                flash("error", err instanceof Error ? err.message : "Could not create trigger.");
              }
            }}
            onToggle={async (triggerId, enabled) => {
              try {
                await api.toggleTrigger(triggerId, enabled);
                setTriggers((await api.listTriggers()).triggers);
                flash("info", enabled ? "Trigger enabled." : "Trigger paused.");
              } catch (err) {
                flash("error", err instanceof Error ? err.message : "Could not update trigger.");
              }
            }}
            onFire={async (triggerId) => {
              try {
                const res = await api.fireTrigger(triggerId);
                setTriggers((await api.listTriggers()).triggers);
                setRuns((await api.listRuns()).runs);
                setActiveRun(res.run);
                const wfRes = await api.getWorkflow(res.run.workflow_id);
                setActiveWorkflow(wfRes.workflow);
                setChatMessages([{ id: `trg-${res.run.run_id}`, role: "assistant", text: pickPlanText(wfRes, settings.language) }]);
                setLogEntries([]);
                subscribeRun(res.run.run_id);
                setNav("new");
                flash("success", `Fired trigger '${res.trigger.name}'.`);
              } catch (err) {
                flash("error", err instanceof Error ? err.message : "Could not fire trigger.");
              }
            }}
            onDelete={async (triggerId) => {
              await api.deleteTrigger(triggerId);
              setTriggers((await api.listTriggers()).triggers);
              flash("info", "Trigger deleted.");
            }}
            onViewLog={handleOpenRunLog}
          />
        )}

        {nav === "gallery" && (
          <GalleryView
            language={settings.language}
            templates={templates}
            installedIds={workflows.map((w) => w.id)}
            onInstall={async (tid) => {
              const res = await api.installTemplate(tid);
              setWorkflows((await api.listWorkflows()).workflows);
              flash("success", `Installed ${res.workflow.name} into My workflows.`);
            }}
            onPreview={handleLoadTemplate}
          />
        )}

        {nav === "settings" && (
          <SettingsView
            settings={settings}
            providers={providers}
            systemProfile={systemProfile}
            onSaveSettings={handleSaveSettings}
            onSaveKey={async (provider, apiKey) => {
              try {
                await api.saveProviderKey(provider, apiKey);
                setProviders((await api.providerStatus()).providers);
                flash("success", `Saved ${provider} key in Windows Credential Manager.`);
              } catch (err) {
                flash("error", err instanceof Error ? err.message : "Could not save API key.");
              }
            }}
            onTestConnection={async (provider, model, baseUrl) => {
              const res = await api.testProvider({ provider, model, base_url: baseUrl || undefined });
              return pickLocalizedMessage(res, settings.language);
            }}
            onListModels={async (provider, baseUrl) => {
              const res = await api.listProviderModels({ provider, base_url: baseUrl || undefined });
              return res;
            }}
            onGenerateDemo={async (targetDir, renamed) => {
              try {
                const res = await api.generateDemoData(targetDir, renamed);
                flash("success", `Created ${res.created_files.length} synthetic demo file(s) in ${res.root}.`);
              } catch (err) {
                flash("error", err instanceof Error ? err.message : "Demo generation refused.");
              }
            }}
            onClearLogs={async () => {
              const res = await api.clearLogs();
              flash("info", `Cleared ${res.cleared_files} log file(s).`);
            }}
            onEmptyTrash={async () => {
              const res = await api.emptyTrash();
              flash("info", `Removed ${res.removed_items} trash item(s).`);
            }}
            onOpenBrowserProfile={async () => {
              try {
                const res = await api.openBrowserProfile();
                flash(
                  "info",
                  `Opened ${res.browser_name} using Worklet's persistent profile. Sign in once, then close that window before running workflows.`
                );
              } catch (err) {
                flash("error", err instanceof Error ? err.message : "Could not open browser profile.");
              }
            }}
          />
        )}
        </div>
      </main>
    </div>
  );
}
