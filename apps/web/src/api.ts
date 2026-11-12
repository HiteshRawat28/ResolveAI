import type {
  IncidentDetail,
  IncidentSummary,
  ScenarioLaunch,
  WorkflowRecovery,
  Approval,
  BenchmarkDashboardData,
  BenchmarkFilters,
} from "./types";

const token =
  import.meta.env.VITE_DEMO_API_TOKEN ?? "alpha-operations-token-local-only";

const headers = (): HeadersInit => ({ Authorization: `Bearer ${token}` });

export function createIdempotencyKey(): string {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `console-${Date.now()}-${Math.random().toString(36).slice(2, 14)}`;
}

async function decode<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as {
      detail?: string;
    } | null;
    throw new Error(payload?.detail ?? `Request failed (${response.status})`);
  }
  return (await response.json()) as T;
}

export async function listIncidents(signal?: AbortSignal) {
  return decode<IncidentSummary[]>(
    await fetch("/api/operations/incidents", { headers: headers(), signal }),
  );
}

export async function listApprovals(signal?: AbortSignal) {
  return decode<Approval[]>(
    await fetch("/api/operations/approvals", { headers: headers(), signal }),
  );
}

export async function getBenchmarkDashboard(
  filters: BenchmarkFilters,
  signal?: AbortSignal,
) {
  const query = new URLSearchParams();
  filters.systems.forEach((system) => query.append("systems", system));
  if (filters.difficulty) query.set("difficulty", filters.difficulty);
  if (filters.family) query.set("family", filters.family);
  if (filters.scenarioId) query.set("scenario_id", filters.scenarioId);
  query.set("runs_per_scenario", String(filters.runsPerScenario ?? 1));
  return decode<BenchmarkDashboardData>(
    await fetch(`/api/operations/benchmarks/dashboard?${query}`, {
      headers: headers(),
      signal,
    }),
  );
}

export async function decideApproval(
  approvalId: string,
  action: "approve" | "reject" | "request-changes",
  comment: string,
) {
  return decode<Approval>(
    await fetch(`/api/operations/approvals/${approvalId}/${action}`, {
      method: "POST",
      headers: { ...headers(), "Content-Type": "application/json" },
      body: JSON.stringify({ comment: comment || null }),
    }),
  );
}

export async function getIncident(id: string, signal?: AbortSignal) {
  return decode<IncidentDetail>(
    await fetch(`/api/operations/incidents/${id}`, {
      headers: headers(),
      signal,
    }),
  );
}

export async function launchScenario(seed: number) {
  return decode<ScenarioLaunch>(
    await fetch(
      "/api/operations/scenarios/payment-captured-order-missing/launch",
      {
        method: "POST",
        headers: {
          ...headers(),
          "Content-Type": "application/json",
          "Idempotency-Key": createIdempotencyKey(),
        },
        body: JSON.stringify({ seed }),
      },
    ),
  );
}

export async function controlWorkflow(
  incidentId: string,
  action: "pause" | "resume" | "cancel",
) {
  return decode<WorkflowRecovery>(
    await fetch(`/api/operations/incidents/${incidentId}/workflow/${action}`, {
      method: "POST",
      headers: headers(),
    }),
  );
}

export async function streamIncident(
  id: string,
  onUpdate: (detail: IncidentDetail) => void,
  signal: AbortSignal,
) {
  const response = await fetch(`/api/operations/incidents/${id}/events`, {
    headers: { ...headers(), Accept: "text/event-stream" },
    signal,
  });
  if (!response.ok || !response.body) {
    throw new Error(`Live updates unavailable (${response.status})`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const messages = buffer.split("\n\n");
    buffer = messages.pop() ?? "";
    for (const message of messages) {
      const data = message
        .split("\n")
        .filter((line) => line.startsWith("data: "))
        .map((line) => line.slice(6))
        .join("\n");
      if (data) onUpdate(JSON.parse(data) as IncidentDetail);
    }
  }
}
