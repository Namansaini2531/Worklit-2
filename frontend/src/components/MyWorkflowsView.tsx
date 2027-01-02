import { useRef, useState } from "react";
import { Download, FileText, Pencil, Play, RotateCcw, Trash2, Upload } from "lucide-react";
import type { Language, RunRecord, SavedWorkflowMeta, StagedImportReview } from "../types";
import { ImportReviewCard } from "./ImportReviewCard";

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
  const isHi = language === "hi";

  const latestRunFor = (workflowId: string): RunRecord | undefined =>
    runs.find((r) => r.workflow_id === workflowId);

  return (
    <div className="page-scroll">
      <div className="page-header">
        <div>
          <h1 className="page-title">{isHi ? "मेरे वर्कफ़्लो" : "My workflows"}</h1>
          <p className="page-subtitle">
            {isHi
              ? "सहेजे गए वर्कफ़्लो चलाएँ, एक्सपोर्ट करें, लॉग देखें या Undo करें।"
              : "Run, edit, export as .worklet, inspect logs, undo file changes, or delete saved workflows."}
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
          <Upload size={16} strokeWidth={1.6} />
          <span>
            {isHi
              ? ".worklet या .kitbag पैकेज आयात करने के लिए यहाँ छोड़ें — चेकसम और अनुमति समीक्षा के बाद ही इंस्टॉल होगा"
              : "Drop a .worklet file here to verify checksums, schema, and review permissions before installing (.kitbag also supported)"}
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
          {isHi ? "फ़ाइल चुनें" : "Choose .worklet"}
        </button>
      </div>

      {workflows.length === 0 ? (
        <div className="empty-state">
          {isHi
            ? "अभी कोई वर्कफ़्लो सहेजा नहीं गया है। गैलरी से इंस्टॉल करें या नया ड्राफ़्ट सहेजें।"
            : "No saved workflows yet. Install one from the Gallery or save a draft from New workflow."}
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
                    <Play size={13} strokeWidth={1.6} />
                    {isHi ? "चलाएँ" : "Run"}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => void onEdit(wf.id)}>
                    <Pencil size={13} strokeWidth={1.6} />
                    {isHi ? "संपादित करें" : "Edit"}
                  </button>
                  <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onExport(wf.id)}>
                    <Download size={13} strokeWidth={1.6} />
                    {isHi ? "एक्सपोर्ट" : "Export"}
                  </button>
                  {lastRun && (
                    <>
                      <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onViewLog(lastRun.run_id)}>
                        <FileText size={13} strokeWidth={1.6} />
                        {isHi ? "लॉग" : "View log"}
                      </button>
                      {!lastRun.dry_run && (
                        <button type="button" className="btn btn-sm btn-quiet" onClick={() => void onUndoRun(lastRun.run_id)}>
                          <RotateCcw size={13} strokeWidth={1.6} />
                          Undo
                        </button>
                      )}
                    </>
                  )}
                  <button type="button" className="btn btn-sm btn-danger" onClick={() => void onDelete(wf.id)}>
                    <Trash2 size={13} strokeWidth={1.6} />
                    {isHi ? "हटाएँ" : "Delete"}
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
