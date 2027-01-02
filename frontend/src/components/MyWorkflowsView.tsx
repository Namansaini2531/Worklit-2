import { useRef, useState } from "react";
import { Download, FileText, Pencil, Play, RotateCcw, Trash2, Upload } from "lucide-react";
import type { Language, RunRecord, SavedWorkflowMeta, StagedImportReview } from "../types";
import { ImportReviewCard } from "./ImportReviewCard";
import { tr } from "../i18n";

interface MyWorkflowsViewProps {
  language: Language;
  workflows: SavedWorkflowMeta[];
  runs: RunRecord[];
  allowedFolders: string[];
  pendingImport: StagedImportReview | null;
  onEdit: (id: string) => Promise<void>;
  onRun: (id: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
  onViewLog: (runId: string) => Promise<void>;
  onUndoRun: (runId: string) => Promise<void>;
  onExport: (id: string) => Promise<void>;
  onStageImport: (file: File) => Promise<void>;
  onCommitImport: (bindings: Record<string, string>) => Promise<void>;
  onCancelImport: () => Promise<void>;
}

export function MyWorkflowsView({
  language,
  workflows,
  runs,
  allowedFolders,
  pendingImport,
  onEdit,
  onRun,
  onDelete,
  onViewLog,
  onUndoRun,
  onExport,
  onStageImport,
  onCommitImport,
  onCancelImport,
}: MyWorkflowsViewProps) {
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const latestRunFor = (workflowId: string): RunRecord | undefined =>
    runs.find((r) => r.workflow_id === workflowId);

  return (
    <div className="page-scroll">
      <div className="page-header">
        <div>
          <h1 className="page-title">{tr(language, "My workflows", "मेरे वर्कफ़्लो", "माझे वर्कफ्लो")}</h1>
          <p className="page-subtitle">
            {tr(
              language,
              "Run, edit, export as .worklet, inspect logs, undo file changes, or delete saved workflows.",
              "सहेजे गए वर्कफ़्लो चलाएँ, एक्सपोर्ट करें, लॉग देखें या Undo करें।",
              "जतन केलेले वर्कफ्लो चालवा, एक्सपोर्ट करा, लॉग पहा किंवा पूर्ववत (Undo) करा."
            )}
          </p>
        </div>
      </div>

      {pendingImport && (
        <ImportReviewCard
          review={pendingImport}
          language={language}
          allowedFolders={allowedFolders}
          onAccept={onCommitImport}
          onCancel={onCancelImport}
        />
      )}

      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const file = e.dataTransfer.files?.[0];
          if (file) void onStageImport(file);
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Upload size={18} strokeWidth={1.75} />
          <span>
            {tr(
              language,
              "Drop a .worklet file here to verify checksums, schema, and review permissions before installing (.kitbag also supported)",
              ".worklet या .kitbag पैकेज आयात करने के लिए यहाँ छोड़ें — चेकसम और अनुमति समीक्षा के बाद ही इंस्टॉल होगा",
              ".worklet किंवा .kitbag पॅकेज आयात करण्यासाठी येथे सोडा — चेकसम आणि परवानगी तपासल्यानंतरच इंस्टॉल होईल"
            )}
          </span>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept=".worklet,.kitbag"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void onStageImport(file);
            e.target.value = "";
          }}
        />
        <button type="button" className="btn btn-sm btn-quiet" onClick={() => fileInputRef.current?.click()}>
          {tr(language, "Choose .worklet", "फ़ाइल चुनें", "फाइल निवडा")}
        </button>
      </div>

      {workflows.length === 0 ? (
        <div className="empty-state">
          {tr(
            language,
            "No saved workflows yet. Install one from the Gallery or save a draft from New workflow.",
            "अभी कोई वर्कफ़्लो सहेजा नहीं गया है। गैलरी से इंस्टॉल करें या नया ड्राफ़्ट सहेजें।",
            "अजून कोणताही वर्कफ्लो जतन केलेला नाही. गॅलरीतून इंस्टॉल करा किंवा नवीन मसुदा जतन करा."
          )}
        </div>
      ) : (
        <div className="card-grid">
          {workflows.map((wf) => {
            const lastRun = latestRunFor(wf.id);
            return (
              <div className="card" key={wf.id}>
                <div className="card-title-row">
                  <h2 className="card-title">{wf.name}</h2>
                  <span className="badge mono">v{wf.version}</span>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <span className={`badge risk-${wf.max_risk}`}>
                    <span className="badge-dot" />
                    {wf.max_risk}
                  </span>
                  <span className="muted mono" style={{ fontSize: 11 }}>{wf.id}</span>
                </div>
                <div className="card-actions">
                  <button type="button" className="btn btn-sm btn-primary" onClick={() => void onRun(wf.id)}>
                    <Play size={15} strokeWidth={1.75} />
                    {tr(language, "Run", "चलाएँ", "चालवा")}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => void onEdit(wf.id)}>
                    <Pencil size={15} strokeWidth={1.75} />
                    {tr(language, "Edit", "संपादित करें", "संपादित करा")}
                  </button>
                  <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onExport(wf.id)}>
                    <Download size={15} strokeWidth={1.75} />
                    {tr(language, "Export", "एक्सपोर्ट", "एक्सपोर्ट")}
                  </button>
                  {lastRun && (
                    <>
                      <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onViewLog(lastRun.run_id)}>
                        <FileText size={15} strokeWidth={1.75} />
                        {tr(language, "View log", "लॉग", "लॉग")}
                      </button>
                      {!lastRun.dry_run && (
                        <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onUndoRun(lastRun.run_id)}>
                          <RotateCcw size={15} strokeWidth={1.75} />
                          {tr(language, "Undo", "Undo", "पूर्ववत")}
                        </button>
                      )}
                    </>
                  )}
                  <button type="button" className="btn btn-sm btn-danger" onClick={() => void onDelete(wf.id)}>
                    <Trash2 size={15} strokeWidth={1.75} />
                    {tr(language, "Delete", "हटाएँ", "हटवा")}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
