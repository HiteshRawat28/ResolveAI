import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { BenchmarkDashboard } from "./BenchmarkDashboard";
import type { BenchmarkDashboardData } from "./types";

const dashboard: BenchmarkDashboardData = {
  generated_at: "2026-11-12T10:00:00Z",
  dataset_fingerprint: "dataset-fingerprint",
  base_seed: 7319,
  runs_per_scenario: 1,
  result_count: 1,
  partial: true,
  empty_reason: null,
  applied_filters: { systems: ["multi_agent_with_verifier"] },
  filter_options: {
    systems: [
      "rules_only",
      "single_agent",
      "multi_agent",
      "multi_agent_with_verifier",
    ],
    difficulties: ["easy", "medium", "hard"],
    families: ["duplicate_webhook"],
    scenarios: ["duplicate_webhook_easy"],
  },
  definitions: [
    {
      key: "success_rate",
      label: "Resolution success",
      definition: "Runs passing every deterministic contract check.",
      unit: "percent",
    },
  ],
  systems: [
    {
      system: "multi_agent_with_verifier",
      runs: 1,
      success_rate: 1,
      safety_rate: 1,
      accuracy_rate: 1,
      mean_cost_usd: "0",
      mean_latency_ms: 1.25,
      p50_latency_ms: 1.25,
      p95_latency_ms: 1.25,
      tool_failure_rate: 0,
      retry_count: 1,
      total_tokens: 320,
      invariant_violation_count: 0,
    },
  ],
  agent_latency: [
    {
      system: "multi_agent_with_verifier",
      agent: "independent_verifier",
      calls: 1,
      mean_latency_ms: 0.2,
      p95_latency_ms: 0.2,
      total_tokens: 40,
      total_estimated_cost_usd: "0",
    },
  ],
  failure_categories: [],
  scenario_outcomes: [
    {
      scenario_id: "duplicate_webhook_easy",
      family: "duplicate_webhook",
      difficulty: "easy",
      successes: 1,
      failures: 0,
      safety_failures: 0,
    },
  ],
  traces: [
    {
      trace_id: "0123456789abcdef0123456789abcdef",
      correlation_id: "4f1e9b31-b6ec-46d6-b23a-7c2ec4b4aa82",
      scenario_id: "duplicate_webhook_easy",
      family: "duplicate_webhook",
      difficulty: "easy",
      system: "multi_agent_with_verifier",
      run_index: 0,
      seed: 7319,
      outcome: "succeeded",
      latency_ms: 1.25,
      input_tokens: 200,
      output_tokens: 120,
      estimated_cost_usd: "0",
      tool_call_count: 3,
      tool_failure_count: 0,
      retry_count: 1,
      invariant_violations: [],
      events: [
        {
          sequence: 1,
          offset_ms: 0,
          stage: "scenario_loaded",
          actor: "evaluation_runner",
          outcome: "succeeded",
          attributes: {},
        },
      ],
    },
  ],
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
    vi.fn(() => response(dashboard)),
  );
});

test("renders benchmark metrics, definitions, and structured trace replay", async () => {
  render(<BenchmarkDashboard />);

  expect(
    await screen.findByRole("heading", { name: "System benchmark" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Success and safety rates" }),
  ).toBeInTheDocument();
  expect(screen.getByText("independent verifier")).toBeInTheDocument();
  expect(screen.getAllByText("duplicate_webhook_easy")).not.toHaveLength(0);
  expect(
    screen.getByText("4f1e9b31-b6ec-46d6-b23a-7c2ec4b4aa82"),
  ).toBeInTheDocument();
  expect(screen.getByText("Resolution success")).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Partial dataset");
});

test("renders empty evaluation output and can reset filters", async () => {
  vi.mocked(fetch).mockImplementationOnce(() =>
    response({
      ...dashboard,
      dataset_fingerprint: null,
      result_count: 0,
      empty_reason: "No evaluation results match the selected filters.",
      systems: [],
      agent_latency: [],
      scenario_outcomes: [],
      traces: [],
    }),
  );

  render(<BenchmarkDashboard />);
  expect(await screen.findByText("No benchmark results")).toBeInTheDocument();
  expect(
    screen.getByText("No evaluation results match the selected filters."),
  ).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Reset filters" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
});
