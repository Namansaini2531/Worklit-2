import { useState } from "react";
import { FileText, Pause, Play, Plus, Trash2, Zap } from "lucide-react";
import type { Language, SavedWorkflowMeta, TriggerRecord, TriggerType } from "../types";
import { tr } from "../i18n";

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

function describeWhen(trg: TriggerRecord, language: Language): string {
  if (trg.trigger_type === "interval") {
    const mins = trg.config.every_minutes ?? 60;
    return tr(language, `Every ${mins} min`, `हर ${mins} मिनट में`, `दर ${mins} मिनिटांनी`);
  }
  if (trg.trigger_type === "daily") {
    const at = trg.config.at_time ?? "09:00";
    return tr(language, `Daily at ${at}`, `रोज़ ${at} बजे`, `दररोज ${at} वाजता`);
  }
  if (trg.trigger_type === "file_watch") {
    const folder = trg.config.folder ?? "";
    const pat = trg.config.pattern ?? "*";
    return tr(
      language,
      `New ${pat} file in ${folder}`,
      `${folder} में नई ${pat} फ़ाइल आने पर`,
      `${folder} मध्ये नवीन ${pat} फाइल आल्यावर`
    );
  }
  return tr(language, "Manual trigger", "मैन्युअल रन", "मॅन्युअल रन");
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
          <h1 className="page-title">{tr(language, "Triggers & actions", "ट्रिगर और एक्शन", "ट्रिगर आणि कृती")}</h1>
          <p className="page-subtitle">
            {tr(
              language,
              "Start saved workflows on a schedule or when a new file lands inside an allowed folder. Risky steps still pause for approval.",
              "समय या नई फ़ाइल आने पर सहेजे गए वर्कफ़्लो शुरू करें। अनुमति वाले चरण हमेशा आपकी स्वीकृति के लिए रुकेंगे।",
              "ठरलेल्या वेळी किंवा नवीन फाइल आल्यावर जतन केलेले वर्कफ्लो सुरू करा. जोखमीचे टप्पे नेहमी तुमची परवानगी घेतील."
            )}
          </p>
        </div>
      </div>

      <section className="settings-section" style={{ maxWidth: 820, marginBottom: 24 }}>
        <h2>{tr(language, "Create trigger", "नया ट्रिगर बनाएँ", "नवीन ट्रिगर तयार करा")}</h2>

        <div className="field">
          <label>{tr(language, "Name", "ट्रिगर का नाम", "ट्रिगरचे नाव")}</label>
          <input
            className="input"
            placeholder={tr(
              language,
              "Example: Organize new PDFs automatically",
              "उदाहरण: PDF आने पर फ़ोल्डर व्यवस्थित करें",
              "उदाहरण: नवीन PDF आल्यावर फोल्डर नीट लावा"
            )}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          <div className="field">
            <label>{tr(language, "When (trigger)", "कब (ट्रिगर)", "कधी (ट्रिगर)")}</label>
            <select
              className="select"
              value={triggerType}
              onChange={(e) => setTriggerType(e.target.value as TriggerType)}
            >
              <option value="file_watch">{tr(language, "New file in folder", "नई फ़ाइल आने पर", "फोल्डरमध्ये नवीन फाइल आल्यावर")}</option>
              <option value="interval">{tr(language, "Every N minutes", "हर N मिनट में", "दर N मिनिटांनी")}</option>
              <option value="daily">{tr(language, "Daily at HH:MM", "रोज़ तय समय पर", "दररोज ठरलेल्या वेळी")}</option>
              <option value="manual">{tr(language, "Manual only", "मैन्युअल", "फक्त मॅन्युअल")}</option>
            </select>
          </div>

          <div className="field">
            <label>{tr(language, "Then (run workflow)", "तब (एक्शन वर्कफ़्लो)", "नंतर (वर्कफ्लो चालवा)")}</label>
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
            <label>{tr(language, "Every N minutes", "अंतराल (मिनट)", "अंतर (मिनिटे)")}</label>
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
            <label>{tr(language, "Local time (24-hour HH:MM)", "समय (24-घंटे HH:MM)", "वेळ (२४-तास HH:MM)")}</label>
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
              <label>{tr(language, "Watch folder (inside allowed folders)", "निगरानी फ़ोल्डर (अनुमत फ़ोल्डर के भीतर)", "लक्ष ठेवण्याचे फोल्डर (परवानगी असलेले)")}</label>
              <input
                className="input mono"
                value={effectiveWatchFolder}
                onChange={(e) => setWatchFolder(e.target.value)}
                placeholder={allowedFolders[0] || "Add an allowed folder in Settings first"}
              />
            </div>
            <div className="field">
              <label>{tr(language, "Filename pattern", "फ़ाइल पैटर्न", "फाइल पॅटर्न")}</label>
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
              <span>{tr(language, "Dry run mode (safe default)", "ड्राई रन (सुरक्षित डिफ़ॉल्ट)", "चाचणी रन मोड (सुरक्षित डिफॉल्ट)")}</span>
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
            <Plus size={16} strokeWidth={1.8} />
            {tr(language, "Create trigger (paused)", "ट्रिगर बनाएँ (रोका हुआ)", "ट्रिगर तयार करा (थांबवलेला)")}
          </button>
        </div>
      </section>

      {triggers.length === 0 ? (
        <div className="empty-state" style={{ maxWidth: 820 }}>
          {tr(
            language,
            "No triggers configured yet. Create one above — new triggers start paused in dry-run mode.",
            "अभी कोई ट्रिगर नहीं बना है। ऊपर से एक सुरक्षित ड्राई-रन ट्रिगर बनाएँ।",
            "अजून कोणताही ट्रिगर तयार केलेला नाही. वरून सुरक्षित चाचणी ट्रिगर तयार करा."
          )}
        </div>
      ) : (
        <div className="card-grid" style={{ maxWidth: 1080 }}>
          {triggers.map((trg) => (
            <div className="card" key={trg.trigger_id}>
              <div className="card-title-row">
                <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Zap size={18} strokeWidth={1.75} style={{ color: trg.enabled ? "var(--accent)" : "var(--ink-muted)" }} />
                  {trg.name}
                </h2>
                <span className={`badge ${trg.enabled ? "status-ok" : ""}`}>
                  <span className="badge-dot" />
                  {trg.enabled
                    ? tr(language, "active", "चालू", "सुरू")
                    : tr(language, "paused", "रुका हुआ", "थांबवलेले")}
                </span>
              </div>

              <div className="diff-box" style={{ marginTop: 0, display: "flex", flexDirection: "column", gap: 4 }}>
                <div>
                  <span className="muted">When: </span>
                  <span className="mono">{describeWhen(trg, language)}</span>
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
                  {trg.enabled ? <Pause size={15} strokeWidth={1.75} /> : <Play size={15} strokeWidth={1.75} />}
                  {trg.enabled
                    ? tr(language, "Pause", "रोकें", "थांबवा")
                    : tr(language, "Enable", "चालू करें", "सुरू करा")}
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => void onFire(trg.trigger_id)}
                >
                  <Zap size={15} strokeWidth={1.75} />
                  {tr(language, "Fire now", "अभी चलाएँ", "आता चालवा")}
                </button>
                {trg.last_run_id && (
                  <button
                    type="button"
                    className="btn btn-sm btn-quiet"
                    onClick={() => void onViewLog(trg.last_run_id!)}
                  >
                    <FileText size={15} strokeWidth={1.75} />
                    {tr(language, "Last log", "लॉग", "लॉग")}
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => void onDelete(trg.trigger_id)}
                >
                  <Trash2 size={15} strokeWidth={1.75} />
                  {tr(language, "Delete", "हटाएँ", "हटवा")}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
