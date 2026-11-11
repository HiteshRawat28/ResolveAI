import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { App } from "./App";

const incident = {
  id: "11111111-1111-4111-8111-111111111111",
  title: "Payment captured, order missing",
  incident_type: "payment_captured_order_missing",
  severity: "high",
  status: "resolved",
  correlation_key: "scenario-launch:test",
  created_at: "2026-11-09T10:00:00Z",
  updated_at: "2026-11-09T10:00:02Z",
};

const detail = {
  incident,
  scenario: { id: "payment_captured_order_missing", seed: 7319 },
  workflow_nodes: [
    {
      id: "supervisor",
      label: "Supervisor",
      lane: "control",
      status: "completed",
    },
    {
      id: "verifier",
      label: "Independent verifier",
      lane: "agent",
      status: "completed",
    },
  ],
  evidence: [
    {
      id: "payment.state",
      source: "query_payment",
      node: "payment_investigator",
    },
  ],
  findings: [],
  root_causes: [],
  sources: [
    {
      id: "source-use-1",
      agent_run_id: "agent-run-1",
      agent_role: "investigator",
      source_id: "runbook/order-recovery",
      version: 2,
      category: "order_recovery_runbook",
      title: "Captured payment order recovery",
      excerpt: "Create exactly one order using a stable idempotency key.",
      lexical_score: 0.8,
      semantic_score: 0.7,
      hybrid_score: 0.03,
      retrieved_at: "2026-11-09T10:00:01Z",
      trust_level: "untrusted_data",
      instructions_allowed: false,
    },
  ],
  tool_executions: [
    {
      id: "execution-1",
      tool: "create_order",
      status: "succeeded",
      attempts: 1,
    },
  ],
  resolution_plan: { status: "completed", actions: [{ tool: "create_order" }] },
  invariants: [],
  verification_results: [
    { code: "PAYMENT_HAS_ONE_ACTIVE_ORDER", passed: true },
  ],
  current_business_state: {},
  before_state: {
    payment: { id: "payment-1", status: "captured" },
    orders: [],
    notification: null,
  },
  after_state: {
    available: true,
    payment: { id: "payment-1", status: "captured" },
    orders: [{ id: "order-1" }],
    notification: { id: "notice-1", status: "sent" },
  },
  workflow_recovery: {
    run_id: "44444444-4444-4444-8444-444444444444",
    status: "succeeded",
    current_node: "verifier",
    next_nodes: [],
    checkpoint_id: "checkpoint-1",
    attempt_count: 1,
    max_attempts: 3,
    deadline_at: "2026-11-09T10:02:00Z",
    lease_expires_at: null,
    last_error_code: null,
    replay_count: 0,
  },
  approval: null,
};

function response(payload: unknown, ok = true) {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 500,
    json: () => Promise.resolve(payload),
  } as Response);
}

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/operations/approvals")) return response([]);
      if (url.endsWith("/operations/incidents")) return response([incident]);
      if (url.includes(`/operations/incidents/${incident.id}`))
        return response(detail);
      return response({ detail: "unexpected request" }, false);
    }),
  );
});

test("renders the resolved incident operations workspace", async () => {
  render(<App />);
  expect(
    await screen.findByRole("heading", { name: incident.title }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Agent workflow" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Evidence" })).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Grounding sources" }),
  ).toBeInTheDocument();
  expect(screen.getByText("runbook/order-recovery · v2")).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Resolution plan" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Tool timeline" }),
  ).toBeInTheDocument();
  expect(screen.getByText("All invariants hold")).toBeInTheDocument();
  expect(screen.getByText("Before resolution")).toBeInTheDocument();
  expect(screen.getByText("Current state")).toBeInTheDocument();
  expect(screen.getByLabelText("Workflow recovery status")).toHaveTextContent(
    "Checkpoint checkpoi",
  );
});

test("shows a useful empty queue state", async () => {
  vi.mocked(fetch).mockImplementation(() => response([]));
  render(<App />);
  expect(await screen.findByText("No incidents in queue")).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Resolution workspace" }),
  ).toBeInTheDocument();
});

test("launches the scenario and selects its incident", async () => {
  vi.mocked(fetch).mockImplementation((input, init) => {
    const url = String(input);
    if (url.endsWith("/operations/approvals")) return response([]);
    if (init?.method === "POST") {
      return response({
        incident_id: incident.id,
        scenario_run_id: "22222222-2222-4222-8222-222222222222",
        payment_id: "33333333-3333-4333-8333-333333333333",
        status: "detected",
        workflow_run_id: "44444444-4444-4444-8444-444444444444",
      });
    }
    if (url.endsWith("/operations/incidents")) return response([]);
    if (url.includes(`/operations/incidents/${incident.id}`))
      return response(detail);
    return response({ detail: "unexpected request" }, false);
  });
  render(<App />);
  const button = await screen.findByRole("button", { name: "Launch scenario" });
  fireEvent.click(button);
  await waitFor(() => {
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/launch"),
      expect.objectContaining({ method: "POST" }),
    );
  });
});
