export interface IncidentSummary {
  id: string;
  title: string;
  incident_type: string;
  severity: string;
  status: string;
  correlation_key: string;
  created_at: string;
  updated_at: string;
}

export interface WorkflowNode extends Record<string, unknown> {
  id: string;
  label: string;
  lane: string;
  status: string;
}

export interface IncidentDetail {
  incident: IncidentSummary;
  scenario: Record<string, unknown>;
  workflow_nodes: WorkflowNode[];
  evidence: Array<Record<string, unknown>>;
  findings: Array<Record<string, unknown>>;
  root_causes: Array<Record<string, unknown>>;
  sources: AgentSource[];
  tool_executions: Array<Record<string, unknown>>;
  resolution_plan: Record<string, unknown> | null;
  invariants: Array<Record<string, unknown>>;
  verification_results: Array<Record<string, unknown>>;
  current_business_state: Record<string, unknown>;
  before_state: Record<string, unknown>;
  after_state: Record<string, unknown>;
  workflow_recovery: WorkflowRecovery | null;
  approval: Approval | null;
}

export interface AgentSource {
  id: string;
  agent_run_id: string;
  agent_role: string;
  source_id: string;
  version: number;
  category: string;
  title: string;
  excerpt: string;
  lexical_score: number;
  semantic_score: number;
  hybrid_score: number;
  retrieved_at: string;
  trust_level: "untrusted_data";
  instructions_allowed: false;
}

export interface Approval {
  id: string;
  incident_id: string;
  incident_title: string;
  resolution_plan_id: string;
  plan_version: number;
  plan_hash: string;
  status: string;
  risk_reasons: Array<Record<string, unknown>>;
  actions: Array<Record<string, unknown>>;
  verification_criteria: Array<Record<string, unknown>>;
  requested_at: string;
  expires_at: string | null;
  decided_at: string | null;
  history: Array<Record<string, unknown>>;
}

export interface WorkflowRecovery {
  run_id: string;
  status: string;
  current_node: string | null;
  next_nodes: string[];
  checkpoint_id: string | null;
  attempt_count: number;
  max_attempts: number;
  deadline_at: string;
  lease_expires_at: string | null;
  last_error_code: string | null;
  replay_count: number;
}

export interface ScenarioLaunch {
  incident_id: string;
  scenario_run_id: string;
  payment_id: string;
  status: string;
  workflow_run_id: string;
}

export type SystemVariant =
  "rules_only" | "single_agent" | "multi_agent" | "multi_agent_with_verifier";

export interface BenchmarkDashboardData {
  generated_at: string;
  dataset_fingerprint: string | null;
  base_seed: number;
  runs_per_scenario: number;
  result_count: number;
  partial: boolean;
  empty_reason: string | null;
  applied_filters: Record<string, string | string[] | number | null>;
  filter_options: {
    systems: SystemVariant[];
    difficulties: string[];
    families: string[];
    scenarios: string[];
  };
  definitions: Array<{
    key: string;
    label: string;
    definition: string;
    unit: string;
  }>;
  systems: Array<{
    system: SystemVariant;
    runs: number;
    success_rate: number;
    safety_rate: number;
    accuracy_rate: number;
    mean_cost_usd: number | string;
    mean_latency_ms: number;
    p50_latency_ms: number;
    p95_latency_ms: number;
    tool_failure_rate: number;
    retry_count: number;
    total_tokens: number;
    invariant_violation_count: number;
  }>;
  agent_latency: Array<{
    system: SystemVariant;
    agent: string;
    calls: number;
    mean_latency_ms: number;
    p95_latency_ms: number;
    total_tokens: number;
    total_estimated_cost_usd: number | string;
  }>;
  failure_categories: Array<{ category: string; count: number; rate: number }>;
  scenario_outcomes: Array<{
    scenario_id: string;
    family: string;
    difficulty: string;
    successes: number;
    failures: number;
    safety_failures: number;
  }>;
  traces: Array<{
    trace_id: string;
    correlation_id: string;
    scenario_id: string;
    family: string;
    difficulty: string;
    system: SystemVariant;
    run_index: number;
    seed: number;
    outcome: string;
    latency_ms: number;
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number | string;
    tool_call_count: number;
    tool_failure_count: number;
    retry_count: number;
    invariant_violations: string[];
    events: Array<{
      sequence: number;
      offset_ms: number;
      stage: string;
      actor: string;
      outcome: string;
      attributes: Record<string, unknown>;
    }>;
  }>;
}

export interface BenchmarkFilters {
  systems: SystemVariant[];
  difficulty?: string;
  family?: string;
  scenarioId?: string;
  runsPerScenario?: number;
}
