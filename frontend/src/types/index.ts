export type ThemeMode = "light" | "dark";

export type PageId =
  | "overview"
  | "factory"
  | "proof-lab"
  | "tasks"
  | "repository"
  | "runs"
  | "reports"
  | "exports"
  | "settings"
  | "help";

export interface DockerStatusInfo {
  connected: boolean;
  info: string;
  harbor_version: string;
  isolated_sandbox_policy: string;
}

export interface ProviderCapabilityInfo {
  active_provider: string;
  active_model: string;
  fallback_model: string | null;
  available_providers: string[];
  model_presets: Record<string, string[]>;
  configured_keys: Record<string, boolean>;
  approved_repositories: string[];
  pinned_base_commit: string;
}

export interface MutantSummaryView {
  mutant_id: string;
  file_path: string;
  symbol_name: string;
  line_number: number;
  category: string;
  description: string;
  status: string;
  duration_sec: number;
  reason: string;
  patch_preview: string;
}

export interface RepairIterationView {
  iteration: number;
  before_score_strict: number;
  after_score_strict: number;
  killed_before: number;
  killed_after: number;
  survived_before: number;
  survived_after: number;
  accepted: boolean;
  oracle_passed: boolean;
  baseline_failed_all: boolean;
  test_node_count: number;
  duration_sec: number;
  tokens_used: number;
  reasoning_summary: string;
  gaps_targeted: string[];
  diagnostic_note: string;
}

export interface MutationShowcasePayload {
  task_slug: string;
  run_id: string;
  is_historical: boolean;
  initial_mutation_score: number;
  final_mutation_score: number;
  score_delta: number;
  initial_killed: number;
  final_killed: number;
  initial_survived: number;
  final_survived: number;
  total_mutants: number;
  duration_sec: number;
  total_tokens: number;
  harbor_nop_rewards: number[];
  harbor_oracle_rewards: number[];
  test_improvement_patch: string;
  iterations: RepairIterationView[];
  before_mutants: MutantSummaryView[];
  after_mutants: MutantSummaryView[];
}

export interface TaskSummaryView {
  slug: string;
  title: string;
  component: string;
  difficulty: string;
  base_commit: string;
  patch_added: number;
  patch_removed: number;
  harbor_nop_rewards: number[];
  harbor_oracle_rewards: number[];
  feature_passed: number;
  feature_total: number;
  regression_passed: number;
  regression_failed: number;
  mutation_before: number | null;
  mutation_after: number | null;
  mutants_killed: number;
  mutants_survived: number;
  models_used: string[];
  is_historical: boolean;
  accepted: boolean;
}

export interface TaskDetailView extends TaskSummaryView {
  instruction_md: string;
  task_toml: string;
  dockerfile: string;
  solution_patch: string;
  test_file_name: string;
  test_code: string;
  fail_to_pass: string[];
  pass_to_pass_count: number;
  harbor_nop_log: string;
  harbor_oracle_log: string;
  harbor_manifest_id: string;
  test_improvement_patch: string;
  improvement_iterations: RepairIterationView[];
  mutants: MutantSummaryView[];
  artifact_hashes: Record<string, string>;
}

export interface RunLogEntry {
  seq: number;
  timestamp: string;
  message: string;
}

export interface RunTaskItem {
  task_id: string;
  slug: string | null;
  stage: string;
  attempt: number;
  max_retries: number;
  title?: string;
  target_module?: string;
  models_used?: string[];
  harbor_docker_verified?: boolean;
  tokens_used?: number;
  duration_sec?: number;
  error_history?: string[];
}

export interface RunStatusView {
  run_id: string;
  mode: "live" | "demo";
  is_historical: boolean;
  status: string;
  cancel_requested: boolean;
  is_active: boolean;
  llm_model: string;
  models_used: string[];
  upstream_url: string;
  base_commit: string;
  max_tasks: number;
  pool_size: number;
  budget: Record<string, unknown>;
  accepted_task_ids: string[];
  rejected_task_ids: string[];
  critic_decisions: Array<Record<string, unknown>>;
  tasks: RunTaskItem[];
  logs: RunLogEntry[];
  last_heartbeat: string | null;
  created_at: string | null;
  updated_at: string | null;
  error_message: string | null;
  resumable: boolean;
}

export interface OverviewResponse {
  app_version: string;
  docker: DockerStatusInfo;
  provider_info: ProviderCapabilityInfo;
  benchmark_summary: Record<string, unknown>;
  export_verification: Record<string, unknown>;
  mutation_showcase: MutationShowcasePayload | null;
  tasks: TaskSummaryView[];
  recent_runs: RunStatusView[];
}

export interface GenerateRunRequest {
  upstream_url: string;
  base_commit: string;
  llm_provider: "gemini" | "openai";
  llm_model: string;
  llm_fallback_model: string | null;
  max_tasks: number;
  pool_size: number;
  max_waves: number;
  max_retries: number;
  budget_tokens: number;
  max_calls: number;
  improve_tests: boolean;
  target_score: number;
  run_harbor: boolean;
  harbor_repeats: number;
  workers: number;
  avoid_existing: boolean;
}

export interface ModuleImportEdge {
  source_module: string;
  target_module: string;
  imported_names?: string[];
  is_relative?: boolean;
  is_type_checking_only?: boolean;
}

export interface RepoInspectResult {
  snapshot: Record<string, unknown>;
  package_name: string;
  module_count: number;
  public_api_count: number;
  test_file_count: number;
  component_summaries: string[];
  modules: Array<{
    module_name: string;
    file_path: string;
    symbol_count: number;
    imports?: Array<ModuleImportEdge | string>;
  }>;
  public_apis: Array<{
    public_name: string;
    kind: string;
    defined_in_module: string;
    signature: string | null;
  }>;
  opportunities: Array<{
    opportunity_id: string;
    title: string;
    target_module: string;
    target_symbols: string[];
    extension_kind: string;
    rationale: string;
    confidence_score: number;
  }>;
}

export interface ExportFileEntry {
  path: string;
  size_bytes: number;
}

export interface ExportSummaryPayload {
  quality_report: Record<string, unknown>;
  quality_markdown: string;
  benchmark_manifest: Record<string, unknown>;
  export_verification: Record<string, unknown>;
  replay_guide: string;
  archive_exists: boolean;
  archive_size_bytes: number;
  archive_name: string;
  export_files?: ExportFileEntry[];
}
