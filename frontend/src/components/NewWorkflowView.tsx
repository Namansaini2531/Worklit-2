import { useRef, useState } from "react";
import { Paperclip, Send, Sparkles } from "lucide-react";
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

export function NewWorkflowView(props: NewWorkflowViewProps) {
  const [prompt, setPrompt] = useState("");
  const [attachedHint, setAttachedHint] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const isHi = props.language === "hi";

  const handleSubmit = async () => {
    const text = prompt.trim();
    if (!text || props.planning) return;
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
      <div className="page-scroll">
        <div className="home-container">
          <h1 className="home-title">
            {isHi ? "अपना वर्कफ़्लो बनाएँ" : "Build a workflow"}
          </h1>
          <p className="home-desc">
            {isHi
              ? "अपना बार-बार होने वाला काम लिखें। Worklit एक जाँचने योग्य, अनुमति-आधारित और Undo करने योग्य योजना बनाता है।"
              : "Describe a repeated chore in plain English or Hindi. Worklit drafts a validated, permission-gated plan that never runs raw shell code."}
          </p>

          <div className="composer-card">
            <textarea
              className="composer-textarea"
              placeholder={
                isHi
                  ? "उदाहरण: मेरी लैब फ़ाइलें ढूँढो, कॉपी का नाम बदलो, ज़िप बनाओ और मॉक पोर्टल पर अपलोड करो"
                  : "Example: Collect my lab files, check the rubric, rename copies, zip them, and prepare upload to 127.0.0.1:8099"
              }
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                  void handleSubmit();
                }
              }}
            />
            {attachedHint && (
              <div className="badge mono" style={{ alignSelf: "flex-start" }}>
                Attached: {attachedHint}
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
                  className="btn btn-sm btn-quiet"
                  onClick={() => fileRef.current?.click()}
                >
                  <Paperclip size={14} strokeWidth={1.6} />
                  {isHi ? "फ़ाइल जोड़ें" : "Attach"}
                </button>
                <div className="lang-toggle" style={{ width: 140 }}>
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

              <button
                type="button"
                className="btn btn-primary"
                disabled={props.planning || !prompt.trim()}
                onClick={() => void handleSubmit()}
              >
                <Sparkles size={15} strokeWidth={1.6} />
                {props.planning
                  ? isHi
                    ? "योजना बन रही है..."
                    : "Drafting..."
                  : isHi
                    ? "योजना बनाएँ"
                    : "Draft workflow"}
              </button>
            </div>
          </div>

          <div className="template-row">
            <span className="muted" style={{ fontSize: 12, alignSelf: "center" }}>
              {isHi ? "बिना API कुंजी के शुरू करें:" : "Ready templates (no API key needed):"}
            </span>
            {props.templates.map((tpl) => (
              <button
                key={tpl.id}
                type="button"
                className="btn btn-sm btn-quiet"
                onClick={() => void props.onLoadTemplate(tpl.id)}
              >
                {tpl.name}
              </button>
            ))}
          </div>

          <h2 className="section-heading">{isHi ? "हाल के रन" : "Recent runs"}</h2>
          {props.recentRuns.length === 0 ? (
            <div className="empty-state">
              {isHi
                ? "अभी कोई रन नहीं हुआ है। ऊपर से कोई टेम्पलेट खोलकर ड्राई रन आज़माएँ।"
                : "No runs recorded yet. Open a ready template above to try a dry run."}
            </div>
          ) : (
            <div className="run-table">
              {props.recentRuns.slice(0, 6).map((run) => (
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
