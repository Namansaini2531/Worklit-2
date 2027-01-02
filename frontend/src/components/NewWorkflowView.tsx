import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowUp, Loader2, Mic, Plus, Send, Square } from "lucide-react";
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
import { formatPermissionChanges } from "./workflowLabels";
import { tr } from "../i18n";
import { useSpeechToText } from "../hooks/useSpeechToText";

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
  localOnly: boolean;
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

type GreetingBucket = "early" | "morning" | "afternoon" | "evening" | "night";

interface GreetingPhrase {
  en: string;
  hi: string;
  mr: string;
}

const GREETINGS: Record<GreetingBucket, GreetingPhrase[]> = {
  early: [
    {
      en: "Early start today",
      hi: "सुबह की शुरुआत बढ़िया हो",
      mr: "सकाळची छान सुरुवात",
    },
    {
      en: "Fresh morning — ready to automate?",
      hi: "आज कौन-सा काम आसान करें?",
      mr: "आज कोणते काम सोपे करूया?",
    },
    {
      en: "Quiet morning for clearing busywork",
      hi: "दोहराव वाले काम आज कम करें?",
      mr: "कंटाळवाणी कामे आजच संपवूया?",
    },
  ],
  morning: [
    {
      en: "Good morning",
      hi: "शुभ प्रभात",
      mr: "शुभ सकाळ",
    },
    {
      en: "Ready to build a workflow?",
      hi: "आज नया वर्कफ़्लो बनाएँ?",
      mr: "आज नवीन वर्कफ्लो बनवूया?",
    },
    {
      en: "What's repeating today?",
      hi: "आज क्या ऑटोमेट करें?",
      mr: "आज काय ऑटोमेट करायचे?",
    },
  ],
  afternoon: [
    {
      en: "Good afternoon",
      hi: "शुभ दोपहर",
      mr: "शुभ दुपार",
    },
    {
      en: "Let's clear the busywork",
      hi: "चलिए रोज़ के काम आसान करें",
      mr: "चला रोजची कामे सोपी करूया",
    },
    {
      en: "What should we automate next?",
      hi: "आज कौन-सा वर्कफ़्लो चलाएँ?",
      mr: "आज कोणता वर्कफ्लो चालवायचा?",
    },
  ],
  evening: [
    {
      en: "Good evening",
      hi: "शुभ संध्या",
      mr: "शुभ संध्याकाळ",
    },
    {
      en: "Wrapping up submissions?",
      hi: "सबमिशन समेट रहे हैं?",
      mr: "सबमिशन पूर्ण करताय का?",
    },
    {
      en: "Tidy up folders before calling it?",
      hi: "आज के फ़ोल्डर व्यवस्थित करें?",
      mr: "आजचे फोल्डर्स नीट लावायचे?",
    },
  ],
  night: [
    {
      en: "Working late?",
      hi: "देर रात तक काम?",
      mr: "उशिरापर्यंत काम सुरू आहे?",
    },
    {
      en: "Late-night lab sprint?",
      hi: "रात की लैब डेडलाइन?",
      mr: "रात्रीची लॅब डेडलाइन?",
    },
    {
      en: "Still up? Hand off the chores",
      hi: "जाग रहे हैं? दोहराव वाला काम मुझे दें",
      mr: "जागे आहात? रोजचे काम माझ्यावर सोडा",
    },
    {
      en: "Quiet hours — what's next?",
      hi: "शांत समय — अगला काम क्या है?",
      mr: "शांत वेळ — पुढे काय करायचे?",
    },
  ],
};

function getGreetingBucket(hour: number): GreetingBucket {
  if (hour >= 5 && hour < 9) return "early";
  if (hour >= 9 && hour < 12) return "morning";
  if (hour >= 12 && hour < 17) return "afternoon";
  if (hour >= 17 && hour < 21) return "evening";
  return "night";
}

function getGreetingText(bucket: GreetingBucket, index: number, language: Language): string {
  const pool = GREETINGS[bucket];
  const item = pool[index % pool.length];
  return tr(language, item.en, item.hi, item.mr);
}

function WorkletHeroMark() {
  return (
    <svg width="36" height="36" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect
        x="2"
        y="2"
        width="20"
        height="20"
        rx="6"
        fill="var(--accent-soft)"
        stroke="var(--border-strong)"
        strokeWidth="1.25"
      />
      <path
        d="M6.6 9.1L9.3 15.1L12 10.3L14.7 15.1L17.4 9.1"
        stroke="var(--accent)"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function NewWorkflowView(props: NewWorkflowViewProps) {
  const [prompt, setPrompt] = useState("");
  const [attachedHint, setAttachedHint] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const lang = props.language;
  const showSlashMenu = prompt.startsWith("/") && !props.activeWorkflow;

  const [greetingState, setGreetingState] = useState<{ bucket: GreetingBucket; index: number }>(() => {
    const bucket = getGreetingBucket(new Date().getHours());
    const poolSize = GREETINGS[bucket].length;
    return { bucket, index: Math.floor(Math.random() * poolSize) };
  });

  useEffect(() => {
    const tick = () => {
      const nextBucket = getGreetingBucket(new Date().getHours());
      setGreetingState((prev) => {
        if (prev.bucket === nextBucket) return prev;
        const poolSize = GREETINGS[nextBucket].length;
        return { bucket: nextBucket, index: Math.floor(Math.random() * poolSize) };
      });
    };
    const timer = window.setInterval(tick, 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const appendTranscript = useCallback((chunk: string) => {
    setPrompt((prev) => {
      const trimmed = prev.trimEnd();
      return trimmed ? `${trimmed} ${chunk}` : chunk;
    });
  }, []);

  const speech = useSpeechToText({
    language: lang,
    localOnly: props.localOnly,
    onFinalText: appendTranscript,
  });

  const micTitle = !speech.supported
    ? tr(
        lang,
        "Voice input requires Microsoft Edge or Chrome",
        "वॉइस इनपुट के लिए Microsoft Edge या Chrome उपयोग करें",
        "व्हॉइस इनपुटसाठी Microsoft Edge किंवा Chrome वापरा"
      )
    : props.localOnly
      ? tr(
          lang,
          "Disabled in Local-only mode (browser speech uses cloud)",
          "लोकल-ओनली मोड में बंद (ब्राउज़र स्पीच क्लाउड का उपयोग करती है)",
          "लोकल-ओन्ली मोडमध्ये बंद (ब्राउझर स्पीच क्लाउड वापरते)"
        )
      : speech.listening
        ? tr(lang, "Stop voice input", "रिकॉर्डिंग रोकें", "रेकॉर्डिंग थांबवा")
        : tr(
            lang,
            `Speak your workflow (${speech.locale})`,
            `बोलकर लिखें (${speech.locale})`,
            `बोलून लिहा (${speech.locale})`
          );

  const slashTemplates = useMemo(() => {
    if (!showSlashMenu) return [];
    const q = prompt.slice(1).trim().toLowerCase();
    if (!q) return props.templates;
    return props.templates.filter(
      (t) => t.name.toLowerCase().includes(q) || t.id.toLowerCase().includes(q)
    );
  }, [prompt, props.templates, showSlashMenu]);

  const handleSubmit = async () => {
    if (speech.listening) {
      speech.stop();
    }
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
            <h1 key={`${greetingState.bucket}-${greetingState.index}`} className="home-greeting">
              {getGreetingText(greetingState.bucket, greetingState.index, props.language)}
            </h1>
          </div>

          <div className="home-composer-wrap">
            {showSlashMenu && (
              <div className="slash-menu" role="listbox" aria-label="Templates">
                {slashTemplates.length === 0 ? (
                  <div className="slash-empty">
                    {tr(lang, "No matching templates", "कोई मेल खाने वाला टेम्पलेट नहीं मिला", "जुळणारे टेम्पलेट सापडले नाही")}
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
                placeholder={tr(
                  lang,
                  "Describe a chore to automate, or type / for templates",
                  "अपना काम लिखें, या टेम्पलेट के लिए / टाइप करें",
                  "तुमचे काम लिहा, किंवा टेम्पलेटसाठी / टाइप करा"
                )}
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

              {(speech.listening || speech.transcribing || speech.error) && (
                <div
                  className={`speech-status-row ${speech.error ? "is-error" : ""}`}
                  role="status"
                  aria-live="polite"
                >
                  {speech.listening ? (
                    <>
                      <span className="speech-dot" aria-hidden="true" />
                      <span>
                        {tr(
                          lang,
                          `Recording ${Math.floor(speech.elapsedSec / 60)}:${String(speech.elapsedSec % 60).padStart(2, "0")} — click stop to transcribe`,
                          `रिकॉर्ड हो रहा है ${Math.floor(speech.elapsedSec / 60)}:${String(speech.elapsedSec % 60).padStart(2, "0")} — पूरा होने पर रोकें`,
                          `रेकॉर्ड सुरू आहे ${Math.floor(speech.elapsedSec / 60)}:${String(speech.elapsedSec % 60).padStart(2, "0")} — पूर्ण झाल्यावर थांबवा`
                        )}
                      </span>
                    </>
                  ) : speech.transcribing ? (
                    <>
                      <Loader2 size={14} strokeWidth={2} className="spin" aria-hidden="true" />
                      <span>
                        {tr(
                          lang,
                          "Transcribing audio with your configured API key...",
                          "आपकी API कुंजी से ऑडियो लिखा जा रहा है...",
                          "तुमच्या API किल्लीने ऑडिओ लिहिला जात आहे..."
                        )}
                      </span>
                    </>
                  ) : (
                    <span>{speech.error}</span>
                  )}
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
                    aria-label={tr(lang, "Attach file", "फ़ाइल जोड़ें", "फाइल जोडा")}
                    title={tr(lang, "Attach file hint", "फ़ाइल जोड़ें", "फाइल जोडा")}
                  >
                    <Plus size={20} strokeWidth={1.8} />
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
                    <button
                      type="button"
                      className={props.language === "mr" ? "active" : ""}
                      onClick={() => props.onLanguageChange("mr")}
                    >
                      मराठी
                    </button>
                  </div>
                </div>

                <div className="toolbar-group" style={{ gap: 10 }}>
                  <button
                    type="button"
                    className="composer-model-btn"
                    onClick={props.onOpenSettings}
                    title={`${props.providerLabel} / ${props.modelName}`}
                  >
                    {props.modelName}
                  </button>

                  <button
                    type="button"
                    className={`composer-icon-btn mic-btn ${speech.listening ? "is-listening" : ""}`}
                    disabled={speech.disabled}
                    onClick={() => {
                      speech.clearError();
                      speech.toggle();
                    }}
                    aria-label={micTitle}
                    aria-pressed={speech.listening}
                    title={micTitle}
                  >
                    {speech.listening ? (
                      <Square size={15} strokeWidth={1.9} />
                    ) : speech.transcribing ? (
                      <Loader2 size={18} strokeWidth={1.9} className="spin" />
                    ) : (
                      <Mic size={19} strokeWidth={1.75} />
                    )}
                  </button>

                  <button
                    type="button"
                    className="composer-send-btn"
                    disabled={props.planning || !prompt.trim()}
                    onClick={() => void handleSubmit()}
                    aria-label={tr(lang, "Draft workflow", "वर्कफ़्लो बनाएँ", "वर्कफ्लो तयार करा")}
                    title={tr(lang, "Draft workflow (Enter)", "वर्कफ़्लो बनाएँ (Enter)", "वर्कफ्लो तयार करा (Enter)")}
                  >
                    {props.planning ? (
                      <Loader2 size={18} strokeWidth={1.9} className="spin" />
                    ) : (
                      <ArrowUp size={18} strokeWidth={2} />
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
                {tr(lang, "Recent runs", "हाल के रन", "अलीकडील रन")}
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
                      {tr(lang, "View log", "लॉग देखें", "लॉग पहा")}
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
          <div style={{ fontWeight: 500 }}>
            {tr(lang, "Adjust workflow", "योजना संवाद", "वर्कफ्लो बदला")}
          </div>
          <button type="button" className="btn btn-sm btn-quiet" onClick={props.onResetDraft}>
            {tr(lang, "Start over", "नया ड्राफ़्ट", "पुन्हा सुरू करा")}
          </button>
        </div>

        <div className="chat-scroll">
          {props.chatMessages.map((msg) => (
            <div key={msg.id} className={`chat-msg ${msg.role}`}>
              <p className="chat-msg-text">{msg.text}</p>
              {msg.repaired && (
                <div className="muted" style={{ fontSize: 11, marginTop: 6 }}>
                  {tr(
                    lang,
                    "Validated after 1 repair attempt.",
                    "1 ऑटो-सुधार प्रयास के बाद सत्यापित।",
                    "१ ऑटो-दुरुस्ती प्रयत्नानंतर प्रमाणित."
                  )}
                </div>
              )}
              {msg.diff && (
                <div className="diff-box">
                  <div className="mono muted" style={{ marginBottom: 4, fontSize: 11 }}>
                    v{msg.diff.from_version} → v{msg.diff.to_version}
                  </div>
                  {msg.diff.added_steps.length > 0 && (
                    <div>
                      {tr(lang, "Added:", "जोड़े गए चरण:", "जोडलेले टप्पे:")} {msg.diff.added_steps.join(", ")}
                    </div>
                  )}
                  {msg.diff.removed_steps.length > 0 && (
                    <div>
                      {tr(lang, "Removed:", "हटाए गए चरण:", "काढलेले टप्पे:")} {msg.diff.removed_steps.join(", ")}
                    </div>
                  )}
                  {msg.diff.permissions.has_new_permissions && (
                    <div className="perm-alert">
                      {tr(lang, "New access:", "नई अनुमतियाँ:", "नवीन परवानग्या:")}{" "}
                      {formatPermissionChanges(msg.diff.permissions.added, props.language).join(" · ")}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="composer-card" style={{ padding: 12 }}>
          {(speech.listening || speech.transcribing || speech.error) && (
            <div
              className={`speech-status-row ${speech.error ? "is-error" : ""}`}
              role="status"
              aria-live="polite"
            >
              {speech.listening ? (
                <>
                  <span className="speech-dot" aria-hidden="true" />
                  <span>
                    {tr(
                      lang,
                      `Recording ${Math.floor(speech.elapsedSec / 60)}:${String(speech.elapsedSec % 60).padStart(2, "0")} — click stop`,
                      `रिकॉर्ड हो रहा है ${Math.floor(speech.elapsedSec / 60)}:${String(speech.elapsedSec % 60).padStart(2, "0")}`,
                      `रेकॉर्ड सुरू आहे ${Math.floor(speech.elapsedSec / 60)}:${String(speech.elapsedSec % 60).padStart(2, "0")}`
                    )}
                  </span>
                </>
              ) : speech.transcribing ? (
                <>
                  <Loader2 size={14} strokeWidth={2} className="spin" aria-hidden="true" />
                  <span>
                    {tr(lang, "Transcribing...", "लिखा जा रहा है...", "लिहिले जात आहे...")}
                  </span>
                </>
              ) : (
                <span>{speech.error}</span>
              )}
            </div>
          )}
          <div className="input-row">
            <input
              className="input"
              placeholder={tr(
                lang,
                "Example: Add an approval gate before uploading",
                "उदाहरण: अंत में एक सारांश रिपोर्ट जोड़ो",
                "उदाहरण: अपलोड करण्यापूर्वी परवानगीचा टप्पा जोडा"
              )}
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
              className={`composer-icon-btn mic-btn ${speech.listening ? "is-listening" : ""}`}
              disabled={speech.disabled}
              onClick={() => {
                speech.clearError();
                speech.toggle();
              }}
              aria-label={micTitle}
              aria-pressed={speech.listening}
              title={micTitle}
            >
              {speech.listening ? (
                <Square size={15} strokeWidth={1.9} />
              ) : speech.transcribing ? (
                <Loader2 size={16} strokeWidth={1.9} className="spin" />
              ) : (
                <Mic size={18} strokeWidth={1.75} />
              )}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={props.planning || !prompt.trim()}
              onClick={() => void handleSubmit()}
            >
              <Send size={16} strokeWidth={1.75} />
              {props.planning ? "..." : tr(lang, "Apply", "भेजें", "लागू करा")}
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
        onClose={props.onResetDraft}
      />
    </div>
  );
}
