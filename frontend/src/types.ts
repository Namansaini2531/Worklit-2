export type RiskLevel = "low" | "medium" | "high" | "critical";
export type Language = "en" | "hi" | "mr";
export type BrowserMode = "auto" | "hidden" | "visible";
export type DefaultBrowser = "auto" | "msedge" | "chrome" | "brave";
export type NavModule = "new" | "workflows" | "triggers" | "gallery" | "settings";

export interface RoleSpec {
  description: string;
  kind: "folder" | "file";
  required: boolean;
  default_known_folder?: string;
}

export interface WorkflowPermissions {
  read_roles: string[];
  write_roles: string[];
  delete_roles: string[];
  network_domains: string[];
  external_actions: string[];
  chain_workflows: string[];
}

export interface WorkflowStep {
  id: string;
  type: string;
  label?: string;
  description?: string;
  params: Record<string, unknown>;
  inputs: string[];
  outputs: string[];
  risk: RiskLevel;
  requires_approval: boolean;
  retry: number;
  repeat_safe: boolean;
}

export interface Workflow {
  schema_version: string;
  id: string;
  name: string;
  version: string;
  description: string;
  language: Language;
  roles: Record<string, RoleSpec>;
  allowed_domains: string[];
  permissions: WorkflowPermissions;
  steps: WorkflowStep[];
  metadata?: {
    created_at?: string;
    updated_at?: string;
    source?: string;
    author?: string;
  };
}

export interface RiskSummary {
  max_risk: RiskLevel;
  approval_steps: number;
  step_count: number;
  uses_model: boolean;
  uses_browser: boolean;
}

export interface WorkflowDiff {
  from_version: string;
  to_version: string;
  added_steps: string[];
  removed_steps: string[];
  modified_steps: Array<{
    id: string;
    changed_fields: string[];
    old_risk?: string;
    new_risk?: string;
  }>;
  reordered: boolean;
  added_roles: string[];
  removed_roles: string[];
  added_domains: string[];
  removed_domains: string[];
  permissions: {
    has_new_permissions: boolean;
    added: WorkflowPermissions;
    removed: Partial<WorkflowPermissions>;
  };
}

export interface SavedWorkflowMeta {
  id: string;
  name: string;
  version: string;
  max_risk: RiskLevel;
  source: string;
  path: string;
  created_at: string;
  updated_at: string;
}

export interface TemplateSummary {
  id: string;
  name: string;
  version: string;
  category?: string;
  description: string;
  roles: Record<string, RoleSpec>;
  permissions: WorkflowPermissions;
  allowed_domains: string[];
  risk_summary: RiskSummary;
}

export interface SystemProfile {
  os: string;
  os_version: string;
  windows_release: string;
  architecture: string;
  ram_total_gb: number;
  ram_available_gb: number;
  browsers: Array<{ id?: string; name: string; path: string; playwright_supported?: boolean }>;
  apps: string[];
  known_folders: Record<string, { path: string; exists: boolean; onedrive_redirected: boolean }>;
  model_profile: {
    tier: string;
    suggested_local_model: string;
    recommendation: string;
  };
}

export interface PendingApproval {
  approval_id: string;
  step_id: string;
  step_type: string;
  prompt_en: string;
  prompt_hi: string;
  action_summary: string;
  default: false;
}

export interface JournalEntry {
  seq: number;
  timestamp: string;
  phase: string;
  action: string;
  status: string;
  reason: string;
  message_en: string;
  message_hi: string;
  message_mr?: string;
  step_id: string | null;
  step_type: string | null;
  paths: string[];
}

export interface RunRecord {
  run_id: string;
  workflow_id: string;
  workflow_name?: string;
  workflow_version?: string;
  dry_run: boolean;
  status: string;
  current_step_index?: number;
  total_steps?: number;
  step_statuses?: Record<string, string>;
  files_touched?: string[];
  pending_approval?: PendingApproval | null;
  error?: string | null;
  started_at: string;
  finished_at?: string | null;
  watch_requested?: boolean;
  entries?: JournalEntry[];
  log_en?: string[];
  log_hi?: string[];
  log_mr?: string[];
  summary?: {
    workflow_name?: string;
    total_steps?: number;
    files_touched?: number;
    error?: string | null;
  };
}

export interface ModelRoute {
  provider: string;
  model: string;
  base_url?: string;
}

export interface DiscoveredModel {
  id: string;
  display_name: string;
  provider: string;
  is_local: boolean;
}

export interface AppSettings {
  provider: string;
  model: string;
  base_url: string;
  model_routes: ModelRoute[];
  allowed_folders: string[];
  default_browser: DefaultBrowser;
  browser_mode: BrowserMode;
  language: Language;
  local_only: boolean;
}

export interface ProviderStatus {
  provider: string;
  is_local: boolean;
  default_model: string;
  has_api_key: boolean;
}

export interface CatalogueStepSpec {
  type: string;
  category: string;
  summary: string;
  uses_model: boolean;
  requires_browser: boolean;
  reversible: boolean;
}

export interface MachineRoleResolution {
  role: string;
  path: string;
  source: "known_folder" | "ranked_folder" | "fallback_allowed" | "unbound";
  confidence: number;
  needs_confirmation: boolean;
  onedrive_redirected: boolean;
  note: string;
  candidates: Array<{
    path: string;
    score: number;
    matched_hints: string[];
    file_count: number;
  }>;
}

export interface MachineAdaptation {
  mode: "deterministic";
  workflow_mutated: boolean;
  suggested_bindings: Record<string, string>;
  role_resolutions: Record<string, MachineRoleResolution>;
  needs_review_count: number;
  warnings: string[];
  compatibility: {
    uses_browser: boolean;
    edge_detected: boolean;
    uses_model: boolean;
    local_only: boolean;
    uses_mock_portal: boolean;
  };
  system_summary: {
    os: string;
    ram_total_gb: number;
    suggested_local_model: string;
  };
}

export interface StagedImportReview {
  stage_id: string;
  manifest: {
    id: string;
    name: string;
    version: string;
    description: string;
    author?: string;
    created_at: string;
  };
  workflow: Workflow;
  risk_summary: RiskSummary;
  permissions: WorkflowPermissions;
  roles: Record<string, RoleSpec>;
  allowed_domains: string[];
  files: string[];
  suggested_bindings: Record<string, string>;
  machine_adaptation?: MachineAdaptation;
  default_accept: false;
}

export type TriggerType = "manual" | "interval" | "daily" | "file_watch";

export interface TriggerRecord {
  trigger_id: string;
  name: string;
  workflow_id: string;
  trigger_type: TriggerType;
  config: {
    every_minutes?: number;
    at_time?: string;
    folder?: string;
    pattern?: string;
    extensions?: string[];
  };
  role_bindings: Record<string, string>;
  enabled: boolean;
  dry_run: boolean;
  cooldown_s: number;
  last_fired_at: string | null;
  last_run_id: string | null;
  last_status: string | null;
  last_reason: string | null;
  fire_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  text: string;
  repaired?: boolean;
  diff?: WorkflowDiff;
}
