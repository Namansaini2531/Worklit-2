import { useMemo, useRef, useState } from "react";
import { ArrowUp, Loader2, Plus, Send } from "lucide-react";
import type {
  CatalogueStepSpec,
  ChatMessage,
  JournalEntry,
  Language,
  RunRecord,
  TemplateSummary,
  Workflow,
  WorkflowDiff,
} from "../types";
import { PlanPanel } from "./PlanPanel";

interface NewWorkflowViewProps {
  language: Language;
  onLanguageChange: (lang: Language) => void;
  templates: TemplateSummary[];
  recentRuns: RunRecord[];
  activeWorkflow: Workflow | null;
  chatMessages: ChatMessage[];
  catalogue: CatalogueStepSpec[];
  activeRun: RunRecord | null;
  logEntries: JournalEntry[];
  latestDiff: WorkflowDiff | null;
  allowedFolders: string[];
  planning: boolean;
  providerLabel: string;
  modelName: string;
  onOpenSettings: () => void;
  onPlanPrompt: (prompt: string) => Promise<void>;
  onChatEdit: (instruction: string) => Promise<void>;
  onLoadTemplate: (templateId: string) => Promise<void>;
  onResetDraft: () => void;
  onSaveWorkflow: () => Promise<void>;
  onRunWorkflow: (dryRun: boolean, roleBindings: Record<string, string>, rollNo: string) => Promise<void>;
  onApprove: (approvalId: string, approved: boolean) => Promise<void>;
  onWatch: () => Promise<void>;
  onUndo: () => Promise<void>;
  onExportNotice: () => void;
  onManualEdit: (op: Record<string, unknown>) => Promise<void>;
  onOpenRunLog: (runId: string) => Promise<void>;
}

function getGreeting(language: Language): string {
  const hour = new Date().getHours();
  if (language === "hi") {
    if (hour < 12) return "शुभ प्रभात";
    if (hour < 17) return "शुभ दोपहर";
    return "शुभ संध्या";
  }
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function WorkletHeroMark() {
  return (
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="2.5" y="2.5" width="19" height="19" rx="5.5" stroke="currentColor" strokeWidth="1.5" />
      <path d="M6.8 9l2.7 6L12 10.3L14.5 15L17.2 9" stroke="var(--accent)" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function NewWorkflowView(props: NewWorkflowViewProps) {
  const [prompt, setPrompt] = useState("");
  const [attachedHint, setAttachedHint] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const isHi = props.language === "hi";
  const showSlashMenu = prompt.startsWith("/") && !props.activeWorkflow;

  const slashTemplates = useMemo(() => {
    if (!showSlashMenu) return [];
    const q = prompt.slice(1).trim().toLowerCase();
    if (!q) return props.templates;
    return props.templates.filter(
      (t) => t.name.toLowerCase().includes(q) || t.id.toLowerCase().includes(q)
    );
  }, [prompt, props.templates, showSlashMenu]);

  const handleSubmit = async () => {
    const text = prompt.trim();
    if (!text || props.planning) return;
    if (showSlashMenu && slashTemplates.length > 0) {
      const target = slashTemplates[0];
      setPrompt("");
      await props.onLoadTemplate(target.id);
      return;
    }
    const finalPrompt = attachedHint ? `${text}\n(Attached file hint: ${attachedHint})` : text;
    setPrompt("");
    setAttachedHint(null);
    if (props.activeWorkflow) {
      await props.onChatEdit(finalPrompt);
    } else {
      await props.onPlanPrompt(finalPrompt);
    }
  };

  if (!props.activeWorkflow) {
    return (
      <div className="page-scroll home-scroll">
        <div className="home-hero">
          <div className="home-greeting-row">
            <WorkletHeroMark />
            <h1 className="home-greeting">{getGreeting(props.language)}</h1>
          </div>

          <div className="home-composer-wrap">
            {showSlashMenu && (
              <div className="slash-menu" role="listbox" aria-label="Templates">
                {slashTemplates.length === 0 ? (
                  <div className="slash-empty">
                    {isHi ? "कोई मेल खाने वाला टेम्पलेट नहीं मिला" : "No matching templates"}
                  </div>
                ) : (
                  slashTemplates.map((tpl) => (
                    <button
                      key={tpl.id}
                      type="button"
                      className="slash-item"
                      onClick={() => {
                        setPrompt("");
                        void props.onLoadTemplate(tpl.id);
                      }}
                    >
                      <span style={{ fontWeight: 500 }}>{tpl.name}</span>
                      <span className="muted mono" style={{ fontSize: 11 }}>
                        {tpl.risk_summary.step_count} steps
                      </span>
                    </button>
                  ))
                )}
              </div>
            )}

            <div className="composer-card home-composer-card">
              <textarea
                className="composer-textarea"
                placeholder={
                  isHi
                    ? "अपना काम लिखें, या टेम्पलेट के लिए / टाइप करें"
                    : "Describe a chore to automate, or type / for templates"
                }
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleSubmit();
                  } else if (e.key === "Escape" && showSlashMenu) {
                    setPrompt("");
                  }
                }}
              />

              {attachedHint && (
                <div className="badge mono" style={{ alignSelf: "flex-start" }}>
                  {attachedHint}
                </div>
              )}

              <div className="composer-toolbar">
                <div className="toolbar-group">
                  <input
                    ref={fileRef}
                    type="file"
                    hidden
                    onChange={(e) => {
                      const name = e.target.files?.[0]?.name ?? null;
                      setAttachedHint(name);
                    }}
                  />
                  <button
                    type="button"
                    className="composer-icon-btn"
                    onClick={() => fileRef.current?.click()}
                    aria-label={isHi ? "फ़ाइल जोड़ें" : "Attach file"}
                    title={isHi ? "फ़ाइल जोड़ें" : "Attach file hint"}
                  >
                    <Plus size={18} strokeWidth={1.6} />
                  </button>

                  <div className="mode-pill-toggle" role="group" aria-label="Language">
                    <button
                      type="button"
                      className={props.language === "en" ? "active" : ""}
                      onClick={() => props.onLanguageChange("en")}
                    >
                      English
                    </button>
                    <button
                      type="button"
                      className={props.language === "hi" ? "active" : ""}
                      onClick={() => props.onLanguageChange("hi")}
                    >
                      हिन्दी
                    </button>
                  </div>
                </div>

                <div className="toolbar-group" style={{ gap: 10 }}>
                  <button
                    type="button"
                    className="composer-model-btn mono"
                    onClick={props.onOpenSettings}
                    title={`${props.providerLabel} / ${props.modelName}`}
                  >
                    {props.modelName}
                  </button>

                  <button
                    type="button"
                    className="composer-send-btn"
                    disabled={props.planning || !prompt.trim()}
                    onClick={() => void handleSubmit()}
                    aria-label={isHi ? "वर्कफ़्लो बनाएँ" : "Draft workflow"}
                    title={isHi ? "वर्कफ़्लो बनाएँ (Enter)" : "Draft workflow (Enter)"}
                  >
                    {props.planning ? (
                      <Loader2 size={16} strokeWidth={1.8} />
                    ) : (
                      <ArrowUp size={16} strokeWidth={1.9} />
                    )}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div className="home-templates">
            {props.templates.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                className="home-template-chip"
                onClick={() => void props.onLoadTemplate(tpl.id)}
              >
                {tpl.name}
              </button>
            ))}
          </div>

          {props.recentRuns.length > 0 && (
            <div className="home-recent">
              <h2 className="section-heading" style={{ marginTop: 0 }}>
                {isHi ? "हाल के रन" : "Recent runs"}
              </h2>
              <div className="run-table">
                {props.recentRuns.slice(0, 5).map((run) => (
                  <div className="run-row" key={run.run_id}>
                    <div>
                      <div style={{ fontWeight: 500 }}>{run.summary?.workflow_name || run.workflow_id}</div>
                      <div className="muted mono" style={{ fontSize: 11 }}>
                        {run.run_id} · {run.dry_run ? "dry run" : "apply"}
                      </div>
                    </div>
                    <span className={`badge status-${run.status}`}>
                      <span className="badge-dot" />
                      {run.status}
                    </span>
                    <span className="muted mono" style={{ fontSize: 11 }}>
                      {run.started_at.slice(0, 19).replace("T", " ")}
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm btn-quiet"
                      onClick={() => void props.onOpenRunLog(run.run_id)}
                    >
                      {isHi ? "लॉग देखें" : "View log"}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="workspace-split">
      <div className="chat-pane">
        <div className="chat-header">
          <div>
            <div style={{ fontWeight: 500 }}>{isHi ? "योजना संवाद" : "Workflow chat"}</div>
            <div className="muted" style={{ fontSize: 12 }}>
              {isHi
                ? "बदलाव माँगें; नई अनुमतियाँ अलग से दिखेंगी"
                : "Request edits; version bumps and new permissions are highlighted"}
            </div>
          </div>
          <button type="button" className="btn btn-sm btn-quiet" onClick={props.onResetDraft}>
            {isHi ? "नया ड्राफ़्ट" : "Start over"}
          </button>
        </div>

        <div className="chat-scroll">
          {props.chatMessages.map((msg) => (
            <div key={msg.id} className={`chat-msg ${msg.role}`}>
              <p className="chat-msg-text">{msg.text}</p>
              {msg.repaired && (
                <div className="muted" style={{ fontSize: 11, marginTop: 6 }}>
                  {isHi
                    ? "1 ऑटो-सुधार प्रयास के बाद सत्यापित।"
                    : "Validated after 1 repair attempt."}
                </div>
              )}
              {msg.diff && (
                <div className="diff-box">
                  <div className="mono" style={{ marginBottom: 4 }}>
                    v{msg.diff.from_version} → v{msg.diff.to_version}
                  </div>
                  {msg.diff.added_steps.length > 0 && (
                    <div>Added steps: {msg.diff.added_steps.join(", ")}</div>
                  )}
                  {msg.diff.removed_steps.length > 0 && (
                    <div>Removed steps: {msg.diff.removed_steps.join(", ")}</div>
                  )}
                  {msg.diff.permissions.has_new_permissions && (
                    <div className="perm-alert">
                      {isHi ? "नई अनुमतियाँ जोड़ी गईं:" : "New permissions added:"}{" "}
                      <span className="mono">{JSON.stringify(msg.diff.permissions.added)}</span>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="composer-card" style={{ padding: 12 }}>
          <div className="input-row">
            <input
              className="input"
              placeholder={
                isHi
                  ? "उदाहरण: अंत में एक सारांश रिपोर्ट जोड़ो"
                  : "Example: Add an approval gate before uploading"
              }
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  void handleSubmit();
                }
              }}
            />
            <button
              type="button"
              className="btn btn-primary"
              disabled={props.planning || !prompt.trim()}
              onClick={() => void handleSubmit()}
            >
              <Send size={14} strokeWidth={1.6} />
              {props.planning ? "..." : isHi ? "भेजें" : "Apply"}
            </button>
          </div>
        </div>
      </div>

      <PlanPanel
        workflow={props.activeWorkflow}
        language={props.language}
        catalogue={props.catalogue}
        activeRun={props.activeRun}
        logEntries={props.logEntries}
        latestDiff={props.latestDiff}
        allowedFolders={props.allowedFolders}
        onSave={props.onSaveWorkflow}
        onRun={props.onRunWorkflow}
        onApprove={props.onApprove}
        onWatch={props.onWatch}
        onUndo={props.onUndo}
        onExportNotice={props.onExportNotice}
        onManualEdit={props.onManualEdit}
      />
    </div>
  );
}
