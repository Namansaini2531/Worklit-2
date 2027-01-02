import type {
  AppSettings,
  CatalogueStepSpec,
  DiscoveredModel,
  JournalEntry,
  Language,
  ProviderStatus,
  RiskSummary,
  RunRecord,
  SavedWorkflowMeta,
  StagedImportReview,
  SystemProfile,
  TemplateSummary,
  TriggerRecord,
  TriggerType,
  Workflow,
  WorkflowDiff,
} from "./types";

function readLaunchToken(): string {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="worklet-token"]');
  return meta?.content ?? "";
}

const TOKEN = readLaunchToken();

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (TOKEN) {
    headers.set("X-Worklet-Token", TOKEN);
  }
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (data.detail?.message_en) {
        message = data.detail.message_en;
      } else if (data.error) {
        message = data.error;
      }
    } catch {
      // keep fallback message
    }
    throw new Error(message);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  catalogue: () => request<{ steps: CatalogueStepSpec[] }>("/api/catalogue"),
  templates: () => request<{ templates: TemplateSummary[] }>("/api/templates"),
  getTemplate: (id: string) =>
    request<{ workflow: Workflow; risk_summary: RiskSummary; plan_en: string; plan_hi: string }>(
      `/api/templates/${encodeURIComponent(id)}`
    ),
  installTemplate: (id: string) =>
    request<{ installed: boolean; workflow: Workflow; risk_summary: RiskSummary }>(
      `/api/gallery/install/${encodeURIComponent(id)}`,
      { method: "POST" }
    ),

  listWorkflows: () => request<{ workflows: SavedWorkflowMeta[] }>("/api/workflows"),
  getWorkflow: (id: string) =>
    request<{ workflow: Workflow; risk_summary: RiskSummary; plan_en: string; plan_hi: string }>(
      `/api/workflows/${encodeURIComponent(id)}`
    ),
  saveWorkflow: (workflow: Workflow) =>
    request<{ workflow: Workflow; risk_summary: RiskSummary }>("/api/workflows", {
      method: "POST",
      body: JSON.stringify({ workflow }),
    }),
  deleteWorkflow: (id: string) =>
    request<{ deleted: string }>(`/api/workflows/${encodeURIComponent(id)}`, { method: "DELETE" }),

  planWorkflow: (prompt: string, language: string) =>
    request<{
      workflow: Workflow;
      plan_en: string;
      plan_hi: string;
      plan_mr?: string;
      repaired: boolean;
      attempts: number;
      risk_summary: RiskSummary;
    }>("/api/workflows/plan", {
      method: "POST",
      body: JSON.stringify({ prompt, language }),
    }),

  chatEdit: (id: string, instruction: string, language: string) =>
    request<{
      workflow: Workflow;
      diff: WorkflowDiff;
      plan_en: string;
      plan_hi: string;
      plan_mr?: string;
      repaired: boolean;
    }>(`/api/workflows/${encodeURIComponent(id)}/chat-edit`, {
      method: "POST",
      body: JSON.stringify({ instruction, language }),
    }),

  manualEdit: (id: string, op: Record<string, unknown>, save = false) =>
    request<{
      workflow: Workflow;
      diff: WorkflowDiff;
      risk_summary: RiskSummary;
      plan_en: string;
      plan_hi: string;
      plan_mr?: string;
    }>(`/api/workflows/${encodeURIComponent(id)}/manual-edit`, {
      method: "POST",
      body: JSON.stringify({ ...op, save }),
    }),

  listRuns: () => request<{ runs: RunRecord[] }>("/api/runs"),
  startRun: (payload: {
    workflow?: Workflow;
    workflow_id?: string;
    allowed_folders?: string[];
    role_bindings: Record<string, string>;
    dry_run: boolean;
    roll_no?: string;
  }) =>
    request<RunRecord>("/api/runs/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getRun: (runId: string) => request<RunRecord>(`/api/runs/${encodeURIComponent(runId)}`),
  getRunLog: (runId: string, lang: "en" | "hi" | "mr") =>
    request<{ run_id: string; language: string; entries: JournalEntry[]; lines: string[] }>(
      `/api/runs/${encodeURIComponent(runId)}/log?lang=${lang}`
    ),
  approveRun: (runId: string, approvalId: string, approved: boolean) =>
    request<{ resolved: boolean; approved: boolean }>(`/api/runs/${encodeURIComponent(runId)}/approve`, {
      method: "POST",
      body: JSON.stringify({ approval_id: approvalId, approved }),
    }),
  resumeRun: (runId: string, continueRun: boolean) =>
    request<{ resumed: boolean; stopped: boolean }>(`/api/runs/${encodeURIComponent(runId)}/resume`, {
      method: "POST",
      body: JSON.stringify({ continue: continueRun }),
    }),
  watchRun: (runId: string) =>
    request<{ watch_requested: boolean }>(`/api/runs/${encodeURIComponent(runId)}/watch`, { method: "POST" }),
  undoRun: (runId: string) =>
    request<{
      restored: string[];
      trashed_created: string[];
      skipped_conflicts: string[];
      irreversible_notices: string[];
    }>(`/api/runs/${encodeURIComponent(runId)}/undo`, { method: "POST" }),

  getSettings: () => request<AppSettings>("/api/settings"),
  updateSettings: (patch: Partial<AppSettings>) =>
    request<AppSettings>("/api/settings", { method: "POST", body: JSON.stringify(patch) }),
  openBrowserProfile: (url?: string) =>
    request<{ opened: boolean; browser_id: string; browser_name: string; profile_dir: string }>(
      "/api/browser/open-profile",
      { method: "POST", body: JSON.stringify(url ? { url } : {}) }
    ),
  providerStatus: () => request<{ providers: ProviderStatus[]; local_only: boolean }>("/api/providers/status"),
  saveProviderKey: (provider: string, api_key: string) =>
    request<{ saved: boolean; provider: string }>("/api/providers/key", {
      method: "POST",
      body: JSON.stringify({ provider, api_key }),
    }),
  listProviderModels: (payload: { provider: string; base_url?: string }) =>
    request<{
      ok: boolean;
      provider: string;
      models: DiscoveredModel[];
      latency_ms: number;
      message_en: string;
      message_hi: string;
    }>("/api/providers/models", { method: "POST", body: JSON.stringify(payload) }),
  testProvider: (payload: { provider: string; model?: string; base_url?: string }) =>
    request<{ ok: boolean; provider: string; model: string; latency_ms: number; message_en: string; message_hi: string }>(
      "/api/providers/test",
      { method: "POST", body: JSON.stringify(payload) }
    ),

  clearLogs: () => request<{ cleared_files: number }>("/api/maintenance/clear-logs", { method: "POST" }),
  emptyTrash: () => request<{ removed_items: number }>("/api/maintenance/empty-trash", { method: "POST" }),

  transcribeSpeech: async (
    audio: Blob,
    language: Language
  ): Promise<{ transcript: string; provider: string; model: string }> => {
    const form = new FormData();
    const ext = audio.type.includes("ogg")
      ? "ogg"
      : audio.type.includes("mp4")
        ? "mp4"
        : audio.type.includes("wav")
          ? "wav"
          : "webm";
    form.append("audio", audio, `dictation.${ext}`);
    form.append("language", language);
    const headers = new Headers();
    if (TOKEN) headers.set("X-Worklet-Token", TOKEN);
    const resp = await fetch("/api/speech/transcribe", {
      method: "POST",
      headers,
      body: form,
    });
    if (!resp.ok) {
      let message = `Transcription failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (typeof data.detail === "string") {
          message = data.detail;
        } else if (data.detail?.message_hi && language !== "en") {
          message = data.detail.message_hi;
        } else if (data.detail?.message_en) {
          message = data.detail.message_en;
        }
      } catch {
        // fallback message
      }
      throw new Error(message);
    }
    return (await resp.json()) as { transcript: string; provider: string; model: string };
  },

  exportKitbag: async (workflowId: string): Promise<void> => {
    const headers = new Headers();
    if (TOKEN) headers.set("X-Worklet-Token", TOKEN);
    const resp = await fetch(`/api/packages/export/${encodeURIComponent(workflowId)}`, { headers });
    if (!resp.ok) {
      let message = `Export failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (typeof data.detail === "string") message = data.detail;
      } catch {
        // fallback message
      }
      throw new Error(message);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${workflowId}.worklet`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  stageImportKitbag: async (file: File): Promise<StagedImportReview> => {
    const form = new FormData();
    form.append("file", file);
    const headers = new Headers();
    if (TOKEN) headers.set("X-Worklet-Token", TOKEN);
    const resp = await fetch("/api/packages/import/stage", { method: "POST", headers, body: form });
    if (!resp.ok) {
      let message = `Import refused (${resp.status})`;
      try {
        const data = await resp.json();
        if (typeof data.detail === "string") message = data.detail;
      } catch {
        // fallback message
      }
      throw new Error(message);
    }
    return resp.json() as Promise<StagedImportReview>;
  },

  commitImportKitbag: (stage_id: string, accepted: boolean, role_bindings: Record<string, string>) =>
    request<{ installed: boolean; workflow: Workflow; risk_summary: RiskSummary }>("/api/packages/import/commit", {
      method: "POST",
      body: JSON.stringify({ stage_id, accepted, role_bindings }),
    }),

  cancelImportKitbag: (stage_id: string) =>
    request<{ cancelled: boolean }>("/api/packages/import/cancel", {
      method: "POST",
      body: JSON.stringify({ stage_id }),
    }),

  getSystemProfile: () => request<SystemProfile>("/api/context/profile"),
  generateDemoData: (target_dir: string, renamed_lab_folder: boolean) =>
    request<{ root: string; lab_folder: string; study_folder: string; created_files: string[] }>(
      "/api/demo/generate",
      { method: "POST", body: JSON.stringify({ target_dir, renamed_lab_folder }) }
    ),

  listTriggers: () => request<{ triggers: TriggerRecord[] }>("/api/triggers"),
  createTrigger: (payload: {
    name: string;
    workflow_id: string;
    trigger_type: TriggerType;
    config: Record<string, unknown>;
    role_bindings?: Record<string, string>;
    enabled: boolean;
    dry_run: boolean;
    cooldown_s: number;
  }) => request<{ trigger: TriggerRecord }>("/api/triggers", { method: "POST", body: JSON.stringify(payload) }),
  toggleTrigger: (triggerId: string, enabled: boolean) =>
    request<{ trigger: TriggerRecord }>(`/api/triggers/${encodeURIComponent(triggerId)}/toggle`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  fireTrigger: (triggerId: string) =>
    request<{ trigger: TriggerRecord; run: RunRecord }>(`/api/triggers/${encodeURIComponent(triggerId)}/fire`, {
      method: "POST",
    }),
  deleteTrigger: (triggerId: string) =>
    request<{ deleted: string }>(`/api/triggers/${encodeURIComponent(triggerId)}`, { method: "DELETE" }),
};

export function openRunSocket(runId: string, onEvent: (ev: Record<string, unknown>) => void): WebSocket {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const url = `${proto}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}?token=${encodeURIComponent(TOKEN)}`;
  const ws = new WebSocket(url);
  ws.onmessage = (msg) => {
    try {
      onEvent(JSON.parse(msg.data));
    } catch {
      // ignore malformed event frames
    }
  };
  return ws;
}
