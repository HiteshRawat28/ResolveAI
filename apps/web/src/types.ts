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
  tool_executions: Array<Record<string, unknown>>;
  resolution_plan: Record<string, unknown> | null;
  invariants: Array<Record<string, unknown>>;
  verification_results: Array<Record<string, unknown>>;
  current_business_state: Record<string, unknown>;
  before_state: Record<string, unknown>;
  after_state: Record<string, unknown>;
}

export interface ScenarioLaunch {
  incident_id: string;
  scenario_run_id: string;
  payment_id: string;
  status: string;
}
