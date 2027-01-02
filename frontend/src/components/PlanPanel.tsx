import { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Download,
  Eye,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Save,
  ShieldAlert,
  TestTube2,
  Trash2,
} from "lucide-react";
import type {
  CatalogueStepSpec,
  JournalEntry,
  Language,
  RunRecord,
  Workflow,
  WorkflowDiff,
} from "../types";

type RightTab = "plan" | "permissions" | "progress" | "files" | "log";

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
  onWatch: () => Promise<void>;
  onUndo: () => Promise<void>;
  onExportNotice: () => void;
  onManualEdit: (op: Record<string, unknown>) => Promise<void>;
}

function riskLabel(risk: string, language: Language): string {
  if (language === "hi") {
    const map: Record<string, string> = {
      low: "कम",
      medium: "मध्यम",
      high: "उच्च",
      critical: "गंभीर",
    };
    return map[risk] ?? risk;
  }
  return risk;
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
  onWatch,
  onUndo,
  onExportNotice,
  onManualEdit,
}: PlanPanelProps) {
  const [tab, setTab] = useState<RightTab>("plan");
  const [editing, setEditing] = useState(false);
  const [showRunSetup, setShowRunSetup] = useState(false);
  const [isDryRunPending, setIsDryRunPending] = useState(true);
  const [rollNo, setRollNo] = useState("CS2027-042");
  const [roleBindings, setRoleBindings] = useState<Record<string, string>>({});
  const [newStepType, setNewStepType] = useState("scan_folder");
  const [newStepLabel, setNewStepLabel] = useState("");
  const [newStepFolder, setNewStepFolder] = useState("");

  const isHi = language === "hi";
  const maxRisk = workflow.steps.reduce<string>((acc, step) => {
    const rank: Record<string, number> = { low: 0, medium: 1, high: 2, critical: 3 };
    return (rank[step.risk] ?? 0) > (rank[acc] ?? 0) ? step.risk : acc;
  }, "low");

  const defaultFolder = allowedFolders[0] ?? "";
  const effectiveBinding = (role: string) => roleBindings[role] ?? defaultFolder;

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
    setTab("progress");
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
  const runActive = activeRun?.status === "running" || activeRun?.status === "waiting_approval";

  return (
    <section className="plan-pane" aria-label="Workflow plan panel">
      <div className="plan-topbar">
        <div className="plan-title-row">
          <h2 className="plan-title">{workflow.name}</h2>
          <span className="badge mono">v{workflow.version}</span>
          <span className={`badge risk-${maxRisk}`}>
            <span className="badge-dot" />
            {riskLabel(maxRisk, language)}
          </span>
          {activeRun && (
            <span className={`badge status-${activeRun.status}`}>
              <span className="badge-dot" />
              {activeRun.status}
            </span>
          )}
        </div>

        <div className="plan-actions">
          <button type="button" className="btn btn-sm" onClick={() => setEditing((v) => !v)}>
            <Pencil size={14} strokeWidth={1.6} />
            {isHi ? "चरण संपादित करें" : "Edit steps"}
          </button>
          <button type="button" className="btn btn-sm" onClick={() => openRunDialog(true)}>
            <TestTube2 size={14} strokeWidth={1.6} />
            {isHi ? "ड्राई रन" : "Test (dry run)"}
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => openRunDialog(false)}>
            <Play size={14} strokeWidth={1.6} />
            {isHi ? "चलाएँ" : "Run"}
          </button>
          <button type="button" className="btn btn-sm btn-quiet" onClick={onSave}>
            <Save size={14} strokeWidth={1.6} />
            {isHi ? "सहेजें" : "Save"}
          </button>
          <button type="button" className="btn btn-sm btn-quiet" onClick={onExportNotice}>
            <Download size={14} strokeWidth={1.6} />
            {isHi ? "एक्सपोर्ट" : "Export"}
          </button>
          {runActive && (
            <button type="button" className="btn btn-sm btn-quiet" onClick={onWatch}>
              <Eye size={14} strokeWidth={1.6} />
              {isHi ? "देखें" : "Watch"}
            </button>
          )}
          {activeRun && !activeRun.dry_run && ["completed", "failed", "cancelled"].includes(activeRun.status) && (
            <button type="button" className="btn btn-sm btn-quiet" onClick={onUndo}>
              <RotateCcw size={14} strokeWidth={1.6} />
              Undo
            </button>
          )}
        </div>

        {showRunSetup && (
          <div className="diff-box" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ fontWeight: 500 }}>
              {isDryRunPending
                ? isHi
                  ? "ड्राई रन के लिए फ़ोल्डर चुनें (कोई फ़ाइल नहीं बदलेगी)"
                  : "Bind folders for dry run (no files change)"
                : isHi
                  ? "रन के लिए फ़ोल्डर चुनें"
                  : "Bind folders for this run"}
            </div>
            {allowedFolders.length === 0 && (
              <div className="perm-alert">
                {isHi
                  ? "पहले सेटिंग्स में कम से कम एक अनुमत फ़ोल्डर जोड़ें।"
                  : "Add at least one allowed folder in Settings before running."}
              </div>
            )}
            {Object.entries(workflow.roles).map(([roleName, spec]) => (
              <div className="field" key={roleName}>
                <label className="mono">{`{${roleName}}`} — {spec.description}</label>
                <input
                  className="input mono"
                  value={effectiveBinding(roleName)}
                  onChange={(e) =>
                    setRoleBindings((prev) => ({ ...prev, [roleName]: e.target.value }))
                  }
                  placeholder={defaultFolder || "Select folder path inside allowed folders"}
                />
              </div>
            ))}
            <div className="field">
              <label>{isHi ? "रोल नंबर (गैर-पासवर्ड)" : "Student roll number (non-secret)"}</label>
              <input className="input mono" value={rollNo} onChange={(e) => setRollNo(e.target.value)} />
            </div>
            <div className="toolbar-group">
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={allowedFolders.length === 0}
                onClick={submitRun}
              >
                {isDryRunPending ? (isHi ? "ड्राई रन शुरू करें" : "Start dry run") : isHi ? "रन शुरू करें" : "Start run"}
              </button>
              <button type="button" className="btn btn-sm btn-quiet" onClick={() => setShowRunSetup(false)}>
                {isHi ? "रद्द करें" : "Cancel"}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="tab-bar" role="tablist">
        {(
          [
            ["plan", isHi ? "योजना" : "Plan"],
            ["permissions", isHi ? "अनुमतियाँ" : "Permissions"],
            ["progress", isHi ? "प्रगति" : "Progress"],
            ["files", isHi ? "फ़ाइलें" : "Files"],
            ["log", isHi ? "लॉग" : "Log"],
          ] as Array<[RightTab, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            role="tab"
            type="button"
            aria-selected={tab === id}
            className={`tab-btn ${tab === id ? "active" : ""}`}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="plan-body">
        {activeRun?.pending_approval && (
          <div className="approval-box" role="alert">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
              <ShieldAlert size={16} strokeWidth={1.6} />
              {isHi ? "स्पष्ट अनुमति आवश्यक (डिफ़ॉल्ट: नहीं)" : "Explicit approval required (default: No)"}
            </div>
            <div style={{ fontSize: 13 }}>
              {isHi ? activeRun.pending_approval.prompt_hi : activeRun.pending_approval.prompt_en}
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
                {isHi ? "नहीं (रद्द करें)" : "No (default)"}
              </button>
              <button
                type="button"
                className="btn btn-sm btn-danger"
                onClick={() => onApprove(activeRun.pending_approval!.approval_id, true)}
              >
                {isHi ? "हाँ, अनुमति दें" : "Approve step"}
              </button>
            </div>
          </div>
        )}

        <div key={tab} className="tab-stage">
        {tab === "plan" && (
          <>
            {workflow.steps.map((step, idx) => (
              <div className="step-row" key={step.id}>
                <div className="step-index mono">{idx + 1}</div>
                <div style={{ minWidth: 0 }}>
                  <div className="step-title">{step.label || step.type}</div>
                  <div className="step-meta mono">
                    {step.id} · {step.type}
                    {step.requires_approval ? (isHi ? " · अनुमति आवश्यक" : " · approval required") : ""}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <span className={`badge risk-${step.risk}`}>{riskLabel(step.risk, language)}</span>
                  {editing && (
                    <>
                      <button
                        type="button"
                        className="btn btn-sm btn-quiet"
                        title="Move up"
                        disabled={idx === 0}
                        onClick={() => moveStep(idx, -1)}
                      >
                        <ArrowUp size={13} strokeWidth={1.6} />
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-quiet"
                        title="Move down"
                        disabled={idx === workflow.steps.length - 1}
                        onClick={() => moveStep(idx, 1)}
                      >
                        <ArrowDown size={13} strokeWidth={1.6} />
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        title="Remove step"
                        disabled={workflow.steps.length <= 1}
                        onClick={() => onManualEdit({ action: "remove_step", step_id: step.id })}
                      >
                        <Trash2 size={13} strokeWidth={1.6} />
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}

            {editing && (
              <div className="card" style={{ padding: 14 }}>
                <div style={{ fontWeight: 500, fontSize: 13 }}>
                  {isHi ? "बिना AI मॉडल के नया चरण जोड़ें" : "Add step manually (no model required)"}
                </div>
                <div className="input-row">
                  <select
                    className="select"
                    value={newStepType}
                    onChange={(e) => setNewStepType(e.target.value)}
                  >
                    {(catalogue.length > 0
                      ? catalogue.filter((s) =>
                          ["scan_folder", "find_files", "read_snippet", "zip", "write_report", "approval"].includes(s.type)
                        )
                      : [{ type: "scan_folder" }, { type: "write_report" }, { type: "approval" }]
                    ).map((item) => (
                      <option key={item.type} value={item.type}>
                        {item.type}
                      </option>
                    ))}
                  </select>
                  <input
                    className="input"
                    placeholder={isHi ? "चरण का नाम" : "Step label"}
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
                    <Plus size={14} strokeWidth={1.6} />
                    {isHi ? "जोड़ें" : "Add step"}
                  </button>
                </div>
              </div>
            )}
          </>
        )}

        {tab === "permissions" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {newPerms?.has_new_permissions && (
              <div className="perm-alert">
                {isHi ? "पिछले बदलाव ने नई अनुमतियाँ जोड़ीं:" : "Latest edit added new permissions:"}{" "}
                <span className="mono">{JSON.stringify(newPerms.added)}</span>
              </div>
            )}
            <PermissionBlock label={isHi ? "पढ़ने के फ़ोल्डर" : "Read roles"} items={workflow.permissions.read_roles} />
            <PermissionBlock label={isHi ? "लिखने के फ़ोल्डर" : "Write roles"} items={workflow.permissions.write_roles} />
            <PermissionBlock label={isHi ? "हटाने के फ़ोल्डर" : "Delete roles"} items={workflow.permissions.delete_roles} />
            <PermissionBlock label={isHi ? "अनुमत डोमेन" : "Allowed domains"} items={workflow.permissions.network_domains} />
            <PermissionBlock label={isHi ? "बाहरी क्रियाएँ" : "External actions"} items={workflow.permissions.external_actions} />
            <PermissionBlock label={isHi ? "श्रृंखलाबद्ध वर्कफ़्लो" : "Chained workflows"} items={workflow.permissions.chain_workflows} />
          </div>
        )}

        {tab === "progress" && (
          <>
            {!activeRun ? (
              <div className="empty-state">
                {isHi
                  ? "लाइव प्रगति देखने के लिए ड्राई रन या रन शुरू करें।"
                  : "Run a dry run or live run to inspect step-by-step progress over WebSocket."}
              </div>
            ) : (
              workflow.steps.map((step, idx) => {
                const st = activeRun.step_statuses?.[step.id] ?? "pending";
                return (
                  <div className="step-row" key={step.id}>
                    <div className="step-index mono">{idx + 1}</div>
                    <div>
                      <div className="step-title">{step.label || step.type}</div>
                      <div className="step-meta mono">{step.id}</div>
                    </div>
                    <span className={`badge status-${st}`}>
                      <span className="badge-dot" />
                      {st}
                    </span>
                  </div>
                );
              })
            )}
            {activeRun?.error && <div className="inline-banner error">{activeRun.error}</div>}
          </>
        )}

        {tab === "files" && (
          <>
            {!activeRun || (activeRun.files_touched?.length ?? 0) === 0 ? (
              <div className="empty-state">
                {isHi ? "अभी तक कोई फ़ाइल नहीं बदली गई।" : "No files touched yet."}
              </div>
            ) : (
              <div className="folder-chip-list">
                {activeRun.files_touched!.map((file) => (
                  <div className="folder-chip mono" key={file}>
                    <span>{file}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {tab === "log" && (
          <div className="log-list">
            {logEntries.length === 0 ? (
              <div className="empty-state">
                {isHi ? "कोई लॉग प्रविष्टि नहीं है।" : "No audit log entries yet."}
              </div>
            ) : (
              logEntries.map((entry) => (
                <div className="log-line" key={entry.seq}>
                  <span className="mono muted">#{String(entry.seq).padStart(3, "0")}</span>
                  <span className={`badge status-${entry.status}`}>{entry.status}</span>
                  <span>{isHi ? entry.message_hi : entry.message_en}</span>
                </div>
              ))
            )}
          </div>
        )}
        </div>
      </div>
    </section>
  );
}

function PermissionBlock({ label, items }: { label: string; items: string[] }) {
  return (
    <div className="card" style={{ padding: 14, gap: 8 }}>
      <div style={{ fontSize: 12, fontWeight: 500 }} className="secondary">
        {label}
      </div>
      {items.length === 0 ? (
        <div className="muted" style={{ fontSize: 12 }}>None</div>
      ) : (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {items.map((item) => (
            <span key={item} className="badge mono">
              {item}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
