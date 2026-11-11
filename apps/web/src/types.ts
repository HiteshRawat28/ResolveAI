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
