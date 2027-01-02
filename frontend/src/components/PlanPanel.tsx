import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Ban,
  Check,
  Download,
  Eye,
  FolderOpen,
  Globe,
  Link2,
  Loader2,
  Minus,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Save,
  ShieldAlert,
  ShieldCheck,
  TestTube2,
  Trash2,
  X,
} from "lucide-react";
import type {
  CatalogueStepSpec,
  JournalEntry,
  Language,
  RunRecord,
  Workflow,
  WorkflowDiff,
} from "../types";
import {
  describeStep,
  formatPermissionChanges,
  formatRisk,
  formatStatus,
  stepTitle,
  stepTypeLabel,
} from "./workflowLabels";
import { pickLogMessage, tr } from "../i18n";

type RightTab = "steps" | "permissions" | "activity";

interface PlanPanelProps {
  workflow: Workflow;
  language: Language;
  catalogue: CatalogueStepSpec[];
  activeRun: RunRecord | null;
  logEntries: JournalEntry[];
  latestDiff: WorkflowDiff | null;
  allowedFolders: string[];
  onSave: () => Promise<void>;
  onRun: (dryRun: boolean, roleBindings: Record<string, string>, rollNo: string) => Promise<void>;
  onApprove: (approvalId: string, approved: boolean) => Promise<void>;
  onResume: (continueRun: boolean) => Promise<void>;
  onWatch: () => Promise<void>;
  onUndo: () => Promise<void>;
  onExportNotice: () => void;
  onManualEdit: (op: Record<string, unknown>) => Promise<void>;
  onClose: () => void;
}

const MANUAL_STEP_TYPES = [
  "scan_folder",
  "find_files",
  "read_snippet",
  "zip",
  "write_report",
  "approval",
];

function StepNodeIcon({ status, index }: { status?: string; index: number }) {
  if (status === "ok" || status === "completed") {
    return <Check size={15} strokeWidth={2.2} />;
  }
  if (status === "running") {
    return <Loader2 size={15} strokeWidth={2} className="spin" />;
  }
  if (status === "blocked") {
    return <Ban size={14} strokeWidth={2} />;
  }
  if (status === "failed" || status === "cancelled") {
    return <X size={15} strokeWidth={2.2} />;
  }
  if (status === "skipped") {
    return <Minus size={15} strokeWidth={2.2} />;
  }
  if (status === "waiting_approval" || status === "waiting_user") {
    return <ShieldAlert size={15} strokeWidth={1.9} />;
  }
  return <span className="mono">{index + 1}</span>;
}

export function PlanPanel({
  workflow,
  language,
  catalogue,
  activeRun,
  logEntries,
  latestDiff,
  allowedFolders,
  onSave,
  onRun,
  onApprove,
  onResume,
  onWatch,
  onUndo,
  onExportNotice,
  onManualEdit,
  onClose,
}: PlanPanelProps) {
  const [tab, setTab] = useState<RightTab>("steps");
  const [editing, setEditing] = useState(false);
  const [showTechnical, setShowTechnical] = useState(false);
  const [showRunSetup, setShowRunSetup] = useState(false);
  const [isDryRunPending, setIsDryRunPending] = useState(true);
  const [rollNo, setRollNo] = useState("CS2027-042");
  const [roleBindings, setRoleBindings] = useState<Record<string, string>>({});
  const [newStepType, setNewStepType] = useState("scan_folder");
  const [newStepLabel, setNewStepLabel] = useState("");
  const [newStepFolder, setNewStepFolder] = useState("");

  const maxRisk = workflow.steps.reduce<string>((acc, step) => {
    const rank: Record<string, number> = { low: 0, medium: 1, high: 2, critical: 3 };
    return (rank[step.risk] ?? 0) > (rank[acc] ?? 0) ? step.risk : acc;
  }, "low");

  const defaultFolder = allowedFolders[0] ?? "";
  const effectiveBinding = (role: string) => roleBindings[role] ?? defaultFolder;
  const roleEntries = Object.entries(workflow.roles);
  const needsFolders = roleEntries.length > 0;
  const needsRollNo =
    roleEntries.some(([r]) => /lab|submiss|roll/i.test(r)) ||
    workflow.steps.some((s) => JSON.stringify(s.params ?? {}).toLowerCase().includes("roll"));
  const missingRequiredFolders = needsFolders && allowedFolders.length === 0;
  const approvalCount = workflow.steps.filter((s) => s.requires_approval).length;
  const filesTouched = activeRun?.files_touched ?? [];
  const activityCount = logEntries.length + filesTouched.length;

  const openRunDialog = (dryRun: boolean) => {
    setIsDryRunPending(dryRun);
    setShowRunSetup(true);
  };

  const submitRun = async () => {
    const bindings: Record<string, string> = {};
    for (const role of Object.keys(workflow.roles)) {
      const value = effectiveBinding(role).trim();
      if (value) bindings[role] = value;
    }
    setShowRunSetup(false);
    setTab("steps");
    await onRun(isDryRunPending, bindings, rollNo.trim() || "CS2027-042");
  };

  const moveStep = async (idx: number, delta: -1 | 1) => {
    const targetIdx = idx + delta;
    if (targetIdx < 0 || targetIdx >= workflow.steps.length) return;
    const order = workflow.steps.map((s) => s.id);
    const [item] = order.splice(idx, 1);
    order.splice(targetIdx, 0, item);
    await onManualEdit({ action: "reorder_steps", order });
  };

  const addSimpleStep = async () => {
    const firstRole = Object.keys(workflow.roles)[0] ?? "lab_folder";
    const folderRef = newStepFolder.trim() || `{${firstRole}}`;
    const id = `step_${Date.now().toString(36).slice(-5)}`;
    let params: Record<string, unknown> = { folder: folderRef };
    if (newStepType === "write_report") {
      params = { dst_path: `${folderRef}/report.md`, format: "md", title: "Workflow Report" };
    } else if (newStepType === "read_snippet") {
      params = { path: folderRef, max_chars: 1200 };
    } else if (newStepType === "approval") {
      params = { prompt: "Approve continuing this workflow?", default: false };
    } else if (newStepType === "zip") {
      params = { src_folder: folderRef, dst_zip: `${folderRef}/bundle.zip` };
    }
    await onManualEdit({
      action: "add_step",
      step: {
        id,
        type: newStepType,
        label: newStepLabel.trim() || undefined,
        params,
      },
    });
    setNewStepLabel("");
  };

  const newPerms = latestDiff?.permissions;
  const newPermLines = newPerms?.has_new_permissions
    ? formatPermissionChanges(newPerms.added, language)
    : [];
  const runActive = activeRun?.status === "running" || activeRun?.status === "waiting_approval";

  const perms = workflow.permissions;
  const usedPermRows = [
    perms.read_roles.length > 0 && {
      key: "read",
      Icon: FolderOpen,
      label: tr(language, "Reads folders", "इन फ़ोल्डरों को पढ़ सकता है", "हे फोल्डर्स वाचू शकतो"),
      items: perms.read_roles,
    },
    perms.write_roles.length > 0 && {
      key: "write",
      Icon: Pencil,
      label: tr(language, "Writes to folders", "इन फ़ोल्डरों में बदलाव कर सकता है", "या फोल्डर्समध्ये बदल करू शकतो"),
      items: perms.write_roles,
    },
    perms.delete_roles.length > 0 && {
      key: "delete",
      Icon: Trash2,
      label: tr(language, "Can delete (to trash)", "फ़ाइलें कचरापेटी में हटा सकता है", "फाइल्स ट्रॅशमध्ये हटवू शकतो"),
      items: perms.delete_roles,
    },
    perms.network_domains.length > 0 && {
      key: "domains",
      Icon: Globe,
      label: tr(language, "Allowed websites", "केवल इन साइटों को खोल सकता है", "फक्त या साइट्स उघडू शकतो"),
      items: perms.network_domains,
    },
    perms.external_actions.length > 0 && {
      key: "actions",
      Icon: ShieldAlert,
      label: tr(language, "External actions (asks first)", "बाहरी क्रियाएँ (पूछकर)", "बाह्य क्रिया (आधी विचारतो)"),
      items: perms.external_actions,
    },
    perms.chain_workflows.length > 0 && {
      key: "chain",
      Icon: Link2,
      label: tr(language, "Runs linked workflows", "जुड़े हुए वर्कफ़्लो चलाता है", "जोडलेले वर्कफ्लो चालवतो"),
      items: perms.chain_workflows,
    },
  ].filter(Boolean) as Array<{
    key: string;
    Icon: typeof FolderOpen;
    label: string;
    items: string[];
  }>;

  const notAllowed: string[] = [];
  if (perms.delete_roles.length === 0) {
    notAllowed.push(tr(language, "deleting files", "फ़ाइलें हटाना", "फाइल्स हटवणे"));
  }
  if (perms.network_domains.length === 0) {
    notAllowed.push(tr(language, "opening websites", "वेबसाइट खोलना", "वेबसाइट्स उघडणे"));
  }
  if (perms.external_actions.length === 0) {
    notAllowed.push(tr(language, "external uploads or submits", "अपलोड/सबमिट करना", "बाह्य अपलोड किंवा सबमिट"));
  }

  const summaryParts: string[] = [];
  summaryParts.push(
    tr(
      language,
      `${workflow.steps.length} ${workflow.steps.length === 1 ? "step" : "steps"}`,
      `${workflow.steps.length} चरण`,
      `${workflow.steps.length} टप्पे`
    )
  );
  if (approvalCount > 0) {
    summaryParts.push(
      tr(
        language,
        `asks first ${approvalCount} ${approvalCount === 1 ? "time" : "times"}`,
        `${approvalCount} जगह पूछेगा`,
        `${approvalCount} ठिकाणी विचारेल`
      )
    );
  }
  const summaryLine = summaryParts.join(" · ");

  const manualOptions =
    catalogue.length > 0
      ? catalogue.filter((s) => MANUAL_STEP_TYPES.includes(s.type))
      : MANUAL_STEP_TYPES.map((type) => ({ type }));

  const canUndo =
    activeRun &&
    !activeRun.dry_run &&
    filesTouched.length > 0 &&
    ["completed", "failed", "cancelled"].includes(activeRun.status);

  return (
    <section className="plan-pane" aria-label="Workflow viewer">
      <div className="plan-topbar">
        <div className="wf-header-block">
          <div className="plan-title-row">
            <h2 className="plan-title">{workflow.name}</h2>
            <span className="muted mono" style={{ fontSize: 12 }}>
              v{workflow.version}
            </span>
            <span className={`badge risk-${maxRisk}`}>
              <span className="badge-dot" />
              {formatRisk(maxRisk, language)}
            </span>
            {activeRun && (
              <span className={`badge status-${activeRun.status}`}>
                <span className="badge-dot" />
                {formatStatus(activeRun.status, language)}
              </span>
            )}
            <button
              type="button"
              className="navbar-icon-btn"
              style={{ marginLeft: "auto" }}
              onClick={onClose}
              aria-label={tr(language, "Close viewer", "व्यूअर बंद करें", "व्ह्यूअर बंद करा")}
              title={tr(language, "Close viewer", "व्यूअर बंद करें", "व्ह्यूअर बंद करा")}
            >
              <X size={16} strokeWidth={1.75} />
            </button>
          </div>
          <p className="wf-summary-line">
            {workflow.description ? `${workflow.description} · ${summaryLine}` : summaryLine}
          </p>
        </div>

        <div className="wf-action-bar">
          <div className="toolbar-group">
            <button type="button" className="btn btn-sm btn-primary" onClick={() => openRunDialog(false)}>
              <Play size={15} strokeWidth={1.75} />
              {tr(language, "Run", "चलाएँ", "चालवा")}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => openRunDialog(true)}>
              <TestTube2 size={15} strokeWidth={1.75} />
              {tr(language, "Dry run", "टेस्ट रन", "चाचणी रन")}
            </button>
            {runActive && (
              <button type="button" className="btn btn-sm btn-quiet" onClick={onWatch}>
                <Eye size={15} strokeWidth={1.75} />
                {tr(language, "Watch", "ब्राउज़र देखें", "ब्राउझर पहा")}
              </button>
            )}
            {canUndo && (
              <button type="button" className="btn btn-sm btn-quiet" onClick={onUndo}>
                <RotateCcw size={15} strokeWidth={1.75} />
                {tr(language, "Undo", "वापस करें", "पूर्ववत")}
              </button>
            )}
          </div>

          <div className="toolbar-group">
            <button
              type="button"
              className={`btn btn-sm ${editing ? "" : "btn-quiet"}`}
              onClick={() => {
                setEditing((v) => !v);
                setTab("steps");
              }}
            >
              <Pencil size={15} strokeWidth={1.75} />
              {editing
                ? tr(language, "Done", "हो गया", "पूर्ण")
                : tr(language, "Edit", "बदलें", "संपादित")}
            </button>
            <button type="button" className="btn btn-sm btn-quiet" onClick={onSave}>
              <Save size={15} strokeWidth={1.75} />
              {tr(language, "Save", "सहेजें", "जतन करा")}
            </button>
            <button type="button" className="btn btn-sm btn-quiet" onClick={onExportNotice}>
              <Download size={15} strokeWidth={1.75} />
              {tr(language, "Export", "एक्सपोर्ट", "एक्सपोर्ट")}
            </button>
          </div>
        </div>

        {showRunSetup && (
          <div className="run-setup-card">
            <div>
              <div style={{ fontWeight: 500, fontSize: 13 }}>
                {isDryRunPending
                  ? tr(
                      language,
                      "Dry run preview (no files or websites will be changed)",
                      "टेस्ट रन (सुरक्षित — कोई फ़ाइल या वेबसाइट नहीं बदलेगी)",
                      "चाचणी रन (सुरक्षित — कोणतीही फाइल किंवा वेबसाइट बदलणार नाही)"
                    )
                  : needsFolders
                    ? tr(
                        language,
                        "Choose folders for this run",
                        "रन शुरू करने से पहले फ़ोल्डर चुनें",
                        "रन सुरू करण्यापूर्वी फोल्डर्स निवडा"
                      )
                    : tr(
                        language,
                        "Ready to run",
                        "चलाने के लिए तैयार",
                        "चालवण्यासाठी तयार"
                      )}
              </div>
              <div className="muted" style={{ fontSize: 12 }}>
                {needsFolders
                  ? tr(
                      language,
                      "Only folders listed in Settings can be used.",
                      "केवल सेटिंग्स में अनुमत फ़ोल्डरों का ही उपयोग होगा।",
                      "फक्त सेटिंग्जमध्ये परवानगी असलेले फोल्डर्स वापरले जातील."
                    )
                  : workflow.allowed_domains.length > 0
                    ? tr(
                        language,
                        `No local folders needed. Allowed websites: ${workflow.allowed_domains.join(", ")}`,
                        `कोई स्थानीय फ़ोल्डर ज़रूरी नहीं। अनुमत साइट्स: ${workflow.allowed_domains.join(", ")}`,
                        `कोणतेही स्थानिक फोल्डर आवश्यक नाही. परवानगी असलेल्या साइट्स: ${workflow.allowed_domains.join(", ")}`
                      )
                    : tr(
                        language,
                        "No local folders needed for this workflow.",
                        "इस वर्कफ़्लो के लिए कोई स्थानीय फ़ोल्डर ज़रूरी नहीं।",
                        "या वर्कफ्लोसाठी कोणतेही स्थानिक फोल्डर आवश्यक नाही."
                      )}
              </div>
            </div>

            {missingRequiredFolders && (
              <div className="perm-alert">
                {tr(
                  language,
                  "Add at least one allowed folder in Settings before running.",
                  "पहले सेटिंग्स में कम से कम एक अनुमत फ़ोल्डर जोड़ें।",
                  "आधी सेटिंग्जमध्ये किमान एक परवानगी असलेला फोल्डर जोडा."
                )}
              </div>
            )}

            {needsFolders && (
              <>
                <datalist id="worklet-allowed-folders">
                  {allowedFolders.map((folder) => (
                    <option key={folder} value={folder} />
                  ))}
                </datalist>

                {roleEntries.map(([roleName, spec]) => (
                  <div className="field" key={roleName}>
                    <label>
                      {spec.description}{" "}
                      <span className="muted mono" style={{ fontWeight: 400 }}>{`{${roleName}}`}</span>
                    </label>
                    <input
                      className="input mono"
                      list="worklet-allowed-folders"
                      value={effectiveBinding(roleName)}
                      onChange={(e) =>
                        setRoleBindings((prev) => ({ ...prev, [roleName]: e.target.value }))
                      }
                      placeholder={defaultFolder || "Pick a folder path"}
                    />
                  </div>
                ))}
              </>
            )}

            {needsRollNo && (
              <div className="field">
                <label>
                  {tr(
                    language,
                    "Roll number (optional, non-secret)",
                    "रोल नंबर (ऐच्छिक, पासवर्ड नहीं)",
                    "रोल नंबर (ऐच्छिक, पासवर्ड नाही)"
                  )}
                </label>
                <input className="input mono" value={rollNo} onChange={(e) => setRollNo(e.target.value)} />
              </div>
            )}

            <div className="toolbar-group">
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={missingRequiredFolders}
                onClick={submitRun}
              >
                {isDryRunPending
                  ? tr(language, "Start dry run", "टेस्ट रन शुरू करें", "चाचणी सुरू करा")
                  : tr(language, "Start run", "अभी चलाएँ", "आता चालवा")}
              </button>
              <button type="button" className="btn btn-sm btn-quiet" onClick={() => setShowRunSetup(false)}>
                {tr(language, "Cancel", "रद्द करें", "रद्द करा")}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="tab-bar" role="tablist">
        <button
          role="tab"
          type="button"
          aria-selected={tab === "steps"}
          className={`tab-btn ${tab === "steps" ? "active" : ""}`}
          onClick={() => setTab("steps")}
        >
          {tr(language, "Steps", "चरण", "टप्पे")}
          <span className="tab-count mono">{workflow.steps.length}</span>
        </button>
        <button
          role="tab"
          type="button"
          aria-selected={tab === "permissions"}
          className={`tab-btn ${tab === "permissions" ? "active" : ""}`}
          onClick={() => setTab("permissions")}
        >
          {tr(language, "Permissions", "अनुमतियाँ", "परवानग्या")}
        </button>
        <button
          role="tab"
          type="button"
          aria-selected={tab === "activity"}
          className={`tab-btn ${tab === "activity" ? "active" : ""}`}
          onClick={() => setTab("activity")}
        >
          {tr(language, "Activity", "गतिविधि और लॉग", "हालचाली व लॉग")}
          {activityCount > 0 && <span className="tab-count mono">{activityCount}</span>}
        </button>
      </div>

      <div className="plan-body">
        {activeRun?.status === "waiting_user" && (
          <div className="approval-box" role="alert">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
              <ShieldAlert size={18} strokeWidth={1.75} />
              {tr(
                language,
                "Action needed in browser window",
                "ब्राउज़र विंडो में कार्रवाई आवश्यक है",
                "ब्राउझर विंडोमध्ये कृती आवश्यक आहे"
              )}
            </div>
            <div style={{ fontSize: 13 }}>
              {activeRun.error ||
                tr(
                  language,
                  "Finish signing in or passing the check in the open browser window, then click Resume.",
                  "खुली ब्राउज़र विंडो में साइन इन या जाँच पूरी कर Resume दबाएँ।",
                  "उघडलेल्या ब्राउझर विंडोमध्ये साइन इन किंवा तपासणी पूर्ण करून Resume दाबा."
                )}
            </div>
            <div className="toolbar-group">
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => void onResume(true)}
              >
                {tr(language, "Resume", "जारी रखें", "पुढे सुरू करा")}
              </button>
              <button
                type="button"
                className="btn btn-sm btn-quiet"
                onClick={() => void onResume(false)}
              >
                {tr(language, "Stop run", "रन रोकें", "रन थांबवा")}
              </button>
            </div>
          </div>
        )}

        {activeRun?.pending_approval && (
          <div className="approval-box" role="alert">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
              <ShieldAlert size={18} strokeWidth={1.75} />
              {tr(
                language,
                "Approval needed (default: No)",
                "आपकी अनुमति चाहिए (डिफ़ॉल्ट: नहीं)",
                "तुमची परवानगी हवी (डिफॉल्ट: नाही)"
              )}
            </div>
            <div style={{ fontSize: 13 }}>
              {language === "en" ? activeRun.pending_approval.prompt_en : activeRun.pending_approval.prompt_hi}
            </div>
            <div className="muted" style={{ fontSize: 12 }}>
              {activeRun.pending_approval.action_summary}
            </div>
            <div className="toolbar-group">
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={() => onApprove(activeRun.pending_approval!.approval_id, false)}
              >
                {tr(language, "No (keep safe)", "नहीं, रोकें", "नाही, थांबवा")}
              </button>
              <button
                type="button"
                className="btn btn-sm btn-danger"
                onClick={() => onApprove(activeRun.pending_approval!.approval_id, true)}
              >
                {tr(language, "Allow step", "हाँ, अनुमति दें", "होय, परवानगी द्या")}
              </button>
            </div>
          </div>
        )}

        <div key={tab} className="tab-stage">
          {tab === "steps" && (
            <>
              <div className="wf-flow">
                {workflow.steps.map((step, idx) => {
                  const st = activeRun?.step_statuses?.[step.id];
                  const isLast = idx === workflow.steps.length - 1;
                  return (
                    <div className="wf-flow-item" key={step.id}>
                      <div className="wf-flow-rail" aria-hidden="true">
                        <div className={`wf-flow-node ${st ? `status-${st}` : ""}`}>
                          <StepNodeIcon status={st} index={idx} />
                        </div>
                        {!isLast && <div className="wf-flow-line" />}
                      </div>

                      <div className={`wf-step-card ${st === "running" ? "is-running" : ""}`}>
                        <div className="wf-step-main">
                          <div className="step-title">{stepTitle(step, language)}</div>
                          <div className="wf-step-desc">{describeStep(step, language)}</div>

                          {(step.requires_approval || step.risk !== "low" || showTechnical) && (
                            <div className="wf-step-tags">
                              {step.requires_approval && (
                                <span className="badge risk-medium">
                                  {tr(language, "Asks first", "पहले पूछेगा", "आधी विचारेल")}
                                </span>
                              )}
                              {step.risk !== "low" && (
                                <span className={`badge risk-${step.risk}`}>
                                  {formatRisk(step.risk, language)}
                                </span>
                              )}
                              {showTechnical && (
                                <span className="muted mono" style={{ fontSize: 11 }}>
                                  {step.id} · {step.type}
                                </span>
                              )}
                            </div>
                          )}
                        </div>

                        <div className="wf-step-right">
                          {st && (
                            <span className={`badge status-${st}`}>
                              <span className="badge-dot" />
                              {formatStatus(st, language)}
                            </span>
                          )}
                          {editing && (
                            <div className="toolbar-group" style={{ gap: 4 }}>
                              <button
                                type="button"
                                className="btn btn-sm btn-quiet"
                                title={tr(language, "Move up", "ऊपर ले जाएँ", "वर न्या")}
                                disabled={idx === 0}
                                onClick={() => moveStep(idx, -1)}
                              >
                                <ArrowUp size={15} strokeWidth={1.75} />
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-quiet"
                                title={tr(language, "Move down", "नीचे ले जाएँ", "खाली न्या")}
                                disabled={isLast}
                                onClick={() => moveStep(idx, 1)}
                              >
                                <ArrowDown size={15} strokeWidth={1.75} />
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-danger"
                                title={tr(language, "Remove step", "हटाएँ", "काढा")}
                                disabled={workflow.steps.length <= 1}
                                onClick={() => onManualEdit({ action: "remove_step", step_id: step.id })}
                              >
                                <Trash2 size={15} strokeWidth={1.75} />
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              {activeRun?.error && activeRun.status !== "waiting_user" && (
                <div className="inline-banner error">{activeRun.error}</div>
              )}

              {editing && (
                <div className="card" style={{ padding: 14 }}>
                  <div style={{ fontWeight: 500, fontSize: 13 }}>
                    {tr(language, "Add a step", "नया चरण जोड़ें", "नवीन टप्पा जोडा")}
                  </div>
                  <div className="input-row">
                    <select
                      className="select"
                      value={newStepType}
                      onChange={(e) => setNewStepType(e.target.value)}
                    >
                      {manualOptions.map((item) => (
                        <option key={item.type} value={item.type}>
                          {stepTypeLabel(item.type, language)}
                        </option>
                      ))}
                    </select>
                    <input
                      className="input"
                      placeholder={tr(language, "Label (optional)", "नाम (ऐच्छिक)", "नाव (ऐच्छिक)")}
                      value={newStepLabel}
                      onChange={(e) => setNewStepLabel(e.target.value)}
                    />
                  </div>
                  <div className="input-row">
                    <input
                      className="input mono"
                      placeholder={`{${Object.keys(workflow.roles)[0] ?? "lab_folder"}}`}
                      value={newStepFolder}
                      onChange={(e) => setNewStepFolder(e.target.value)}
                    />
                    <button type="button" className="btn btn-sm btn-primary" onClick={addSimpleStep}>
                      <Plus size={16} strokeWidth={1.8} />
                      {tr(language, "Add", "जोड़ें", "जोडा")}
                    </button>
                  </div>
                </div>
              )}

              <div className="wf-footer-toggle">
                <button
                  type="button"
                  className="wf-tech-btn"
                  aria-pressed={showTechnical}
                  onClick={() => setShowTechnical((v) => !v)}
                >
                  {showTechnical
                    ? tr(language, "Hide technical details", "तकनीकी विवरण छुपाएँ", "तांत्रिक तपशील लपवा")
                    : tr(language, "Show technical details", "तकनीकी विवरण दिखाएँ", "तांत्रिक तपशील दाखवा")}
                </button>
              </div>
            </>
          )}

          {tab === "permissions" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {newPermLines.length > 0 && (
                <div className="perm-alert">
                  <div style={{ fontWeight: 500, marginBottom: 4 }}>
                    {tr(
                      language,
                      "Latest edit added new access:",
                      "पिछले बदलाव में नई अनुमतियाँ जुड़ीं:",
                      "मागील बदलात नवीन परवानग्या जोडल्या:"
                    )}
                  </div>
                  <div>{newPermLines.join(" · ")}</div>
                </div>
              )}

              {usedPermRows.length === 0 ? (
                <div className="empty-state">
                  {tr(
                    language,
                    "This workflow requires no folder, website, or external permissions.",
                    "इस वर्कफ़्लो को किसी फ़ोल्डर या वेबसाइट की विशेष अनुमति नहीं चाहिए।",
                    "या वर्कफ्लोला कोणत्याही फोल्डर किंवा वेबसाइटची विशेष परवानगी लागत नाही."
                  )}
                </div>
              ) : (
                <div className="perm-list-card">
                  {usedPermRows.map(({ key, Icon, label, items }) => (
                    <div className="perm-list-row" key={key}>
                      <div className="perm-list-label">
                        <Icon size={18} strokeWidth={1.75} />
                        <span>{label}</span>
                      </div>
                      <div className="perm-list-items">
                        {items.map((item) => (
                          <span key={item} className="badge mono">
                            {item}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {notAllowed.length > 0 && (
                <div className="perm-safe-note">
                  <ShieldCheck size={18} strokeWidth={1.75} />
                  <span>
                    {tr(
                      language,
                      `Does not allow: ${notAllowed.join(", ")}.`,
                      `अनुमति नहीं: ${notAllowed.join(", ")}।`,
                      `परवानगी नाही: ${notAllowed.join(", ")}.`
                    )}
                  </span>
                </div>
              )}
            </div>
          )}

          {tab === "activity" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              {filesTouched.length > 0 && (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div className="wf-section-label">
                    {tr(language, "Files touched", "बदली या पढ़ी गई फ़ाइलें", "बदललेल्या किंवा वाचलेल्या फाइल्स")}{" "}
                    <span className="muted mono">({filesTouched.length})</span>
                  </div>
                  <div className="folder-chip-list">
                    {filesTouched.map((file) => (
                      <div className="folder-chip mono" key={file}>
                        <span>{file}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div className="wf-section-label">
                  {tr(language, "Audit log", "ऑडिट लॉग", "ऑडिट लॉग")}{" "}
                  {logEntries.length > 0 && <span className="muted mono">({logEntries.length})</span>}
                </div>
                {logEntries.length === 0 ? (
                  <div className="empty-state">
                    {tr(
                      language,
                      "No activity yet. Start a dry run or live run to see every step logged in plain language.",
                      "अभी कोई गतिविधि नहीं है। टेस्ट रन या रन चलाकर देखें।",
                      "अजून कोणतीही नोंद नाही. चाचणी रन किंवा लाइव्ह रन सुरू करून पहा."
                    )}
                  </div>
                ) : (
                  <div className="log-list">
                    {logEntries.map((entry) => (
                      <div className="log-line" key={entry.seq}>
                        <span className="mono muted">#{String(entry.seq).padStart(2, "0")}</span>
                        <span className={`badge status-${entry.status}`}>
                          {formatStatus(entry.status, language)}
                        </span>
                        <span>{pickLogMessage(entry, language)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
