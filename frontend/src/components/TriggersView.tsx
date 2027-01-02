import { useState } from "react";
import { FileText, Pause, Play, Plus, Trash2, Zap } from "lucide-react";
import type { Language, SavedWorkflowMeta, TriggerRecord, TriggerType } from "../types";

interface TriggersViewProps {
  language: Language;
  triggers: TriggerRecord[];
  workflows: SavedWorkflowMeta[];
  allowedFolders: string[];
  onCreate: (payload: {
    name: string;
    workflow_id: string;
    trigger_type: TriggerType;
    config: Record<string, unknown>;
    enabled: boolean;
    dry_run: boolean;
    cooldown_s: number;
  }) => Promise<void>;
  onToggle: (triggerId: string, enabled: boolean) => Promise<void>;
  onFire: (triggerId: string) => Promise<void>;
  onDelete: (triggerId: string) => Promise<void>;
  onViewLog: (runId: string) => Promise<void>;
}

function describeWhen(trg: TriggerRecord, isHi: boolean): string {
  if (trg.trigger_type === "interval") {
    return isHi
      ? `हर ${trg.config.every_minutes ?? 60} मिनट में`
      : `Every ${trg.config.every_minutes ?? 60} min`;
  }
  if (trg.trigger_type === "daily") {
    return isHi
      ? `रोज़ ${trg.config.at_time ?? "09:00"} बजे`
      : `Daily at ${trg.config.at_time ?? "09:00"}`;
  }
  if (trg.trigger_type === "file_watch") {
    return isHi
      ? `${trg.config.folder ?? ""} में नई ${trg.config.pattern ?? "*"} फ़ाइल आने पर`
      : `New ${trg.config.pattern ?? "*"} file in ${trg.config.folder ?? ""}`;
  }
  return isHi ? "मैन्युअल रन" : "Manual trigger";
}

export function TriggersView({
  language,
  triggers,
  workflows,
  allowedFolders,
  onCreate,
  onToggle,
  onFire,
  onDelete,
  onViewLog,
}: TriggersViewProps) {
  const isHi = language === "hi";
  const [name, setName] = useState("");
  const [workflowId, setWorkflowId] = useState(workflows[0]?.id ?? "");
  const [triggerType, setTriggerType] = useState<TriggerType>("file_watch");
  const [everyMinutes, setEveryMinutes] = useState("60");
  const [atTime, setAtTime] = useState("18:00");
  const [watchFolder, setWatchFolder] = useState(allowedFolders[0] ?? "");
  const [watchPattern, setWatchPattern] = useState("*.pdf");
  const [cooldownS, setCooldownS] = useState("60");
  const [dryRun, setDryRun] = useState(true);

  const selectedWorkflowId = workflowId || workflows[0]?.id || "";
  const effectiveWatchFolder = watchFolder || allowedFolders[0] || "";

  const handleCreate = async () => {
    if (!selectedWorkflowId || !name.trim()) return;
    let config: Record<string, unknown> = {};
    if (triggerType === "interval") {
      config = { every_minutes: Math.max(1, Number(everyMinutes) || 60) };
    } else if (triggerType === "daily") {
      config = { at_time: atTime.trim() || "18:00" };
    } else if (triggerType === "file_watch") {
      config = { folder: effectiveWatchFolder, pattern: watchPattern.trim() || "*" };
    }
    await onCreate({
      name: name.trim(),
      workflow_id: selectedWorkflowId,
      trigger_type: triggerType,
      config,
      enabled: false, // Paused by default for safety.
      dry_run: dryRun,
      cooldown_s: Math.max(15, Number(cooldownS) || 60),
    });
    setName("");
  };

  const wfName = (id: string) => workflows.find((w) => w.id === id)?.name ?? id;

  return (
    <div className="page-scroll">
      <div className="page-header">
        <div>
          <h1 className="page-title">{isHi ? "ट्रिगर और एक्शन" : "Triggers & actions"}</h1>
          <p className="page-subtitle">
            {isHi
              ? "समय या नई फ़ाइल आने पर सहेजे गए वर्कफ़्लो शुरू करें। अनुमति वाले चरण हमेशा आपकी स्वीकृति के लिए रुकेंगे।"
              : "Start saved workflows on a schedule or when a new file lands inside an allowed folder. Risky steps still pause for approval."}
          </p>
        </div>
      </div>

      <section className="settings-section" style={{ maxWidth: 820, marginBottom: 24 }}>
        <h2>{isHi ? "नया ट्रिगर बनाएँ" : "Create trigger"}</h2>

        <div className="field">
          <label>{isHi ? "ट्रिगर का नाम" : "Name"}</label>
          <input
            className="input"
            placeholder={isHi ? "उदाहरण: PDF आने पर फ़ोल्डर व्यवस्थित करें" : "Example: Organize new PDFs automatically"}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          <div className="field">
            <label>{isHi ? "कब (ट्रिगर)" : "When (trigger)"}</label>
            <select
              className="select"
              value={triggerType}
              onChange={(e) => setTriggerType(e.target.value as TriggerType)}
            >
              <option value="file_watch">{isHi ? "नई फ़ाइल आने पर" : "New file in folder"}</option>
              <option value="interval">{isHi ? "हर N मिनट में" : "Every N minutes"}</option>
              <option value="daily">{isHi ? "रोज़ तय समय पर" : "Daily at HH:MM"}</option>
              <option value="manual">{isHi ? "मैन्युअल" : "Manual only"}</option>
            </select>
          </div>

          <div className="field">
            <label>{isHi ? "तब (एक्शन वर्कफ़्लो)" : "Then (run workflow)"}</label>
            <select
              className="select"
              value={selectedWorkflowId}
              onChange={(e) => setWorkflowId(e.target.value)}
              disabled={workflows.length === 0}
            >
              {workflows.length === 0 ? (
                <option value="">No saved workflows</option>
              ) : (
                workflows.map((wf) => (
                  <option key={wf.id} value={wf.id}>
                    {wf.name} (v{wf.version})
                  </option>
                ))
              )}
            </select>
          </div>
        </div>

        {triggerType === "interval" && (
          <div className="field" style={{ maxWidth: 240 }}>
            <label>{isHi ? "अंतराल (मिनट)" : "Every N minutes"}</label>
            <input
              className="input mono"
              type="number"
              min={1}
              max={10080}
              value={everyMinutes}
              onChange={(e) => setEveryMinutes(e.target.value)}
            />
          </div>
        )}

        {triggerType === "daily" && (
          <div className="field" style={{ maxWidth: 240 }}>
            <label>{isHi ? "समय (24-घंटे HH:MM)" : "Local time (24-hour HH:MM)"}</label>
            <input
              className="input mono"
              type="time"
              value={atTime}
              onChange={(e) => setAtTime(e.target.value)}
            />
          </div>
        )}

        {triggerType === "file_watch" && (
          <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.5fr) minmax(0, 1fr)", gap: 12 }}>
            <div className="field">
              <label>{isHi ? "निगरानी फ़ोल्डर (अनुमत फ़ोल्डर के भीतर)" : "Watch folder (inside allowed folders)"}</label>
              <input
                className="input mono"
                value={effectiveWatchFolder}
                onChange={(e) => setWatchFolder(e.target.value)}
                placeholder={allowedFolders[0] || "Add an allowed folder in Settings first"}
              />
            </div>
            <div className="field">
              <label>{isHi ? "फ़ाइल पैटर्न" : "Filename pattern"}</label>
              <input
                className="input mono"
                value={watchPattern}
                onChange={(e) => setWatchPattern(e.target.value)}
                placeholder="*.pdf"
              />
            </div>
          </div>
        )}

        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
          <div className="toolbar-group" style={{ gap: 16 }}>
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
              <input
                type="checkbox"
                checked={dryRun}
                onChange={(e) => setDryRun(e.target.checked)}
              />
              <span>{isHi ? "ड्राई रन (सुरक्षित डिफ़ॉल्ट)" : "Dry run mode (safe default)"}</span>
            </label>
            <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12 }}>
              <span className="muted">Cooldown (s)</span>
              <input
                className="input mono"
                style={{ width: 76, height: 30 }}
                type="number"
                min={15}
                value={cooldownS}
                onChange={(e) => setCooldownS(e.target.value)}
              />
            </div>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            disabled={!name.trim() || !selectedWorkflowId || (triggerType === "file_watch" && !effectiveWatchFolder)}
            onClick={() => void handleCreate()}
          >
            <Plus size={14} strokeWidth={1.6} />
            {isHi ? "ट्रिगर बनाएँ (रोका हुआ)" : "Create trigger (paused)"}
          </button>
        </div>
      </section>

      {triggers.length === 0 ? (
        <div className="empty-state" style={{ maxWidth: 820 }}>
          {isHi
            ? "अभी कोई ट्रिगर नहीं बना है। ऊपर से एक सुरक्षित ड्राई-रन ट्रिगर बनाएँ।"
            : "No triggers configured yet. Create one above — new triggers start paused in dry-run mode."}
        </div>
      ) : (
        <div className="card-grid" style={{ maxWidth: 1080 }}>
          {triggers.map((trg) => (
            <div className="card" key={trg.trigger_id}>
              <div className="card-title-row">
                <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Zap size={15} strokeWidth={1.6} style={{ color: trg.enabled ? "var(--accent)" : "var(--ink-muted)" }} />
                  {trg.name}
                </h2>
                <span className={`badge ${trg.enabled ? "status-ok" : ""}`}>
                  <span className="badge-dot" />
                  {trg.enabled ? (isHi ? "चालू" : "active") : isHi ? "रुका हुआ" : "paused"}
                </span>
              </div>

              <div className="diff-box" style={{ marginTop: 0, display: "flex", flexDirection: "column", gap: 4 }}>
                <div>
                  <span className="muted">When: </span>
                  <span className="mono">{describeWhen(trg, isHi)}</span>
                </div>
                <div>
                  <span className="muted">Then: </span>
                  <strong>{wfName(trg.workflow_id)}</strong>{" "}
                  <span className="badge mono">{trg.dry_run ? "dry run" : "live"}</span>
                </div>
              </div>

              <div className="muted" style={{ fontSize: 12 }}>
                <span className="mono">Fired {trg.fire_count}×</span>
                {trg.last_fired_at ? ` · Last: ${trg.last_fired_at.slice(0, 19).replace("T", " ")}` : ""}
                {trg.last_reason ? ` · ${trg.last_reason}` : ""}
              </div>

              <div className="card-actions">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => void onToggle(trg.trigger_id, !trg.enabled)}
                >
                  {trg.enabled ? <Pause size={13} strokeWidth={1.6} /> : <Play size={13} strokeWidth={1.6} />}
                  {trg.enabled ? (isHi ? "रोकें" : "Pause") : isHi ? "चालू करें" : "Enable"}
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => void onFire(trg.trigger_id)}
                >
                  <Zap size={13} strokeWidth={1.6} />
                  {isHi ? "अभी चलाएँ" : "Fire now"}
                </button>
                {trg.last_run_id && (
                  <button
                    type="button"
                    className="btn btn-sm btn-quiet"
                    onClick={() => void onViewLog(trg.last_run_id!)}
                  >
                    <FileText size={13} strokeWidth={1.6} />
                    {isHi ? "लॉग" : "Last log"}
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => void onDelete(trg.trigger_id)}
                >
                  <Trash2 size={13} strokeWidth={1.6} />
                  {isHi ? "हटाएँ" : "Delete"}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
