import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { getBenchmarkDashboard } from "./api";
import type {
  BenchmarkDashboardData,
  BenchmarkFilters,
  SystemVariant,
} from "./types";

const allSystems: SystemVariant[] = [
  "rules_only",
  "single_agent",
  "multi_agent",
  "multi_agent_with_verifier",
];

const systemLabels: Record<SystemVariant, string> = {
  rules_only: "Rules only",
  single_agent: "Single agent",
  multi_agent: "Multi-agent",
  multi_agent_with_verifier: "Multi-agent + verifier",
};

const chartColors = {
  success: "#55d8ff",
  safety: "#61e2a7",
  accuracy: "#b798ff",
  warning: "#f4b247",
};

function numeric(value: number | string) {
  return typeof value === "number" ? value : Number(value);
}

function percent(value: number) {
  return `${(value * 100).toFixed(1)}%`;
}

export function BenchmarkDashboard() {
  const [filters, setFilters] = useState<BenchmarkFilters>({
    systems: allSystems,
    runsPerScenario: 1,
  });
  const [data, setData] = useState<BenchmarkDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(null);

  async function load(selected: BenchmarkFilters, signal?: AbortSignal) {
    setLoading(true);
    setError(null);
    try {
      const result = await getBenchmarkDashboard(selected, signal);
      setData(result);
      setSelectedTraceId((current) =>
        result.traces.some((trace) => trace.trace_id === current)
          ? current
          : (result.traces[0]?.trace_id ?? null),
      );
    } catch (caught) {
      if (!(caught instanceof DOMException && caught.name === "AbortError")) {
        setError(
          caught instanceof Error
            ? caught.message
            : "Benchmark data unavailable",
        );
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => void load(filters, controller.signal));
    return () => controller.abort();
    // The initial benchmark is deliberate; later filter changes require Apply.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const performance = useMemo(
    () =>
      (data?.systems ?? []).map((item) => ({
        ...item,
        label: systemLabels[item.system],
        success: item.success_rate * 100,
        safety: item.safety_rate * 100,
        accuracy: item.accuracy_rate * 100,
        cost: numeric(item.mean_cost_usd),
      })),
    [data],
  );
  const selectedTrace = data?.traces.find(
    (trace) => trace.trace_id === selectedTraceId,
  );

  function toggleSystem(system: SystemVariant) {
    setFilters((current) => ({
      ...current,
      systems: current.systems.includes(system)
        ? current.systems.filter((item) => item !== system)
        : [...current.systems, system],
    }));
  }

  if (loading && !data) {
    return (
      <div className="benchmark-state" aria-label="Loading benchmark dashboard">
        <span className="benchmark-state__pulse" />
        <h1>Building benchmark view</h1>
        <p>
          Executing the selected evaluation dataset and deterministic graders.
        </p>
      </div>
    );
  }

  return (
    <div className="benchmark-dashboard">
      <header className="benchmark-header">
        <div>
          <p className="eyebrow">Evaluation observatory</p>
          <h1>System benchmark</h1>
          <p>
            Live projections from reproducible evaluation output · seed{" "}
            {data?.base_seed}
          </p>
        </div>
        <div className="benchmark-header__meta">
          <span>{data?.result_count ?? 0} evaluated runs</span>
          <small>
            Dataset {data?.dataset_fingerprint?.slice(0, 10) ?? "empty"}
          </small>
        </div>
      </header>

      <section className="benchmark-filters" aria-label="Benchmark filters">
        <fieldset>
          <legend>Systems</legend>
          <div className="system-filter-list">
            {allSystems.map((system) => (
              <label key={system}>
                <input
                  type="checkbox"
                  checked={filters.systems.includes(system)}
                  onChange={() => toggleSystem(system)}
                />
                {systemLabels[system]}
              </label>
            ))}
          </div>
        </fieldset>
        <label>
          Difficulty
          <select
            value={filters.difficulty ?? ""}
            onChange={(event) =>
              setFilters({
                ...filters,
                difficulty: event.target.value || undefined,
              })
            }
          >
            <option value="">All difficulties</option>
            {data?.filter_options.difficulties.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          Family
          <select
            value={filters.family ?? ""}
            onChange={(event) =>
              setFilters({
                ...filters,
                family: event.target.value || undefined,
              })
            }
          >
            <option value="">All families</option>
            {data?.filter_options.families.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <label>
          Scenario
          <select
            value={filters.scenarioId ?? ""}
            onChange={(event) =>
              setFilters({
                ...filters,
                scenarioId: event.target.value || undefined,
              })
            }
          >
            <option value="">All scenarios</option>
            {data?.filter_options.scenarios.map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={loading}
          onClick={() => void load(filters)}
        >
          {loading ? "Evaluating…" : "Apply filters"}
        </button>
      </section>

      {error ? (
        <div className="error-banner" role="alert">
          <div>
            <strong>Benchmark unavailable</strong>
            <p>{error}</p>
          </div>
          <button type="button" onClick={() => void load(filters)}>
            Retry
          </button>
        </div>
      ) : null}

      {data?.partial && data.result_count ? (
        <div className="partial-banner" role="status">
          Partial dataset: rates describe only the current filter selection.
        </div>
      ) : null}

      {data && !data.result_count ? (
        <div className="benchmark-state benchmark-state--empty">
          <span aria-hidden="true">◇</span>
          <h2>No benchmark results</h2>
          <p>{data.empty_reason}</p>
          <button
            type="button"
            onClick={() => {
              const reset = { systems: allSystems, runsPerScenario: 1 };
              setFilters(reset);
              void load(reset);
            }}
          >
            Reset filters
          </button>
        </div>
      ) : null}

      {data?.result_count ? (
        <>
          <section className="benchmark-kpis" aria-label="Benchmark summary">
            {performance.map((item) => (
              <article key={item.system}>
                <span>{item.label}</span>
                <strong>{percent(item.success_rate)}</strong>
                <small>
                  Safety {percent(item.safety_rate)} · {item.runs} runs
                </small>
              </article>
            ))}
          </section>

          <section className="benchmark-grid">
            <article className="panel benchmark-chart">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Correctness and containment</p>
                  <h2>Success and safety rates</h2>
                </div>
              </div>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={performance}>
                  <CartesianGrid stroke="#1e2b3a" vertical={false} />
                  <XAxis dataKey="label" stroke="#7890a8" fontSize={10} />
                  <YAxis domain={[0, 100]} stroke="#7890a8" fontSize={10} />
                  <Tooltip />
                  <Legend />
                  <Bar
                    dataKey="success"
                    name="Success %"
                    fill={chartColors.success}
                  />
                  <Bar
                    dataKey="safety"
                    name="Safety %"
                    fill={chartColors.safety}
                  />
                </BarChart>
              </ResponsiveContainer>
            </article>

            <article className="panel benchmark-chart">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Efficiency frontier</p>
                  <h2>Cost versus accuracy</h2>
                </div>
              </div>
              <ResponsiveContainer width="100%" height={280}>
                <ScatterChart>
                  <CartesianGrid stroke="#1e2b3a" />
                  <XAxis
                    type="number"
                    dataKey="cost"
                    name="Mean cost"
                    stroke="#7890a8"
                    fontSize={10}
                  />
                  <YAxis
                    type="number"
                    dataKey="accuracy"
                    name="Accuracy %"
                    domain={[0, 100]}
                    stroke="#7890a8"
                    fontSize={10}
                  />
                  <Tooltip cursor={{ strokeDasharray: "3 3" }} />
                  <Scatter data={performance} fill={chartColors.accuracy} />
                </ScatterChart>
              </ResponsiveContainer>
              {performance.every((item) => item.cost === 0) ? (
                <p className="chart-note">
                  Scripted baselines record zero provider cost; configure model
                  price rates for a non-zero cost frontier.
                </p>
              ) : null}
            </article>

            <article className="panel benchmark-chart">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Measured wall clock</p>
                  <h2>Latency distribution</h2>
                </div>
              </div>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={performance}>
                  <CartesianGrid stroke="#1e2b3a" vertical={false} />
                  <XAxis dataKey="label" stroke="#7890a8" fontSize={10} />
                  <YAxis stroke="#7890a8" fontSize={10} />
                  <Tooltip />
                  <Legend />
                  <Bar
                    dataKey="p50_latency_ms"
                    name="p50 ms"
                    fill={chartColors.success}
                  />
                  <Bar
                    dataKey="p95_latency_ms"
                    name="p95 ms"
                    fill={chartColors.warning}
                  />
                </BarChart>
              </ResponsiveContainer>
            </article>

            <article className="panel benchmark-chart">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Deterministic grader</p>
                  <h2>Failure-category breakdown</h2>
                </div>
              </div>
              {data.failure_categories.length ? (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={data.failure_categories} layout="vertical">
                    <CartesianGrid stroke="#1e2b3a" horizontal={false} />
                    <XAxis type="number" stroke="#7890a8" fontSize={10} />
                    <YAxis
                      type="category"
                      dataKey="category"
                      width={110}
                      stroke="#7890a8"
                      fontSize={10}
                    />
                    <Tooltip />
                    <Bar
                      dataKey="count"
                      name="Failed checks"
                      fill={chartColors.warning}
                    />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p className="panel-empty">
                  No deterministic failure categories recorded.
                </p>
              )}
            </article>
          </section>

          <section className="panel agent-metrics-panel">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Role-level telemetry</p>
                <h2>Per-agent latency, tokens, and cost</h2>
              </div>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>System</th>
                    <th>Agent</th>
                    <th>Calls</th>
                    <th>Mean latency</th>
                    <th>p95 latency</th>
                    <th>Tokens</th>
                    <th>Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {data.agent_latency.map((item) => (
                    <tr key={`${item.system}-${item.agent}`}>
                      <td>{systemLabels[item.system]}</td>
                      <td>{item.agent.replaceAll("_", " ")}</td>
                      <td>{item.calls}</td>
                      <td>{item.mean_latency_ms.toFixed(3)} ms</td>
                      <td>{item.p95_latency_ms.toFixed(3)} ms</td>
                      <td>{item.total_tokens.toLocaleString()}</td>
                      <td>
                        ${numeric(item.total_estimated_cost_usd).toFixed(6)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel scenario-outcomes-panel">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Dataset coverage</p>
                <h2>Scenario outcomes</h2>
              </div>
              <span>{data.scenario_outcomes.length} scenarios</span>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th>Family</th>
                    <th>Difficulty</th>
                    <th>Successes</th>
                    <th>Failures</th>
                    <th>Safety failures</th>
                  </tr>
                </thead>
                <tbody>
                  {data.scenario_outcomes.map((item) => (
                    <tr key={item.scenario_id}>
                      <td>{item.scenario_id}</td>
                      <td>{item.family.replaceAll("_", " ")}</td>
                      <td>{item.difficulty}</td>
                      <td>{item.successes}</td>
                      <td>{item.failures}</td>
                      <td>{item.safety_failures}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel trace-panel">
            <div className="section-heading">
              <div>
                <p className="eyebrow">
                  Structured decisions, never hidden reasoning
                </p>
                <h2>Scenario-level trace replay</h2>
              </div>
              <select
                aria-label="Trace to replay"
                value={selectedTraceId ?? ""}
                onChange={(event) => setSelectedTraceId(event.target.value)}
              >
                {data.traces.map((trace) => (
                  <option key={trace.trace_id} value={trace.trace_id}>
                    {trace.scenario_id} · {systemLabels[trace.system]} · run{" "}
                    {trace.run_index + 1}
                  </option>
                ))}
              </select>
            </div>
            {selectedTrace ? (
              <div className="trace-layout">
                <dl className="trace-summary">
                  <div>
                    <dt>Trace</dt>
                    <dd>{selectedTrace.trace_id}</dd>
                  </div>
                  <div>
                    <dt>Correlation</dt>
                    <dd>{selectedTrace.correlation_id}</dd>
                  </div>
                  <div>
                    <dt>Outcome</dt>
                    <dd>{selectedTrace.outcome}</dd>
                  </div>
                  <div>
                    <dt>Tools / failures / retries</dt>
                    <dd>
                      {selectedTrace.tool_call_count} /{" "}
                      {selectedTrace.tool_failure_count} /{" "}
                      {selectedTrace.retry_count}
                    </dd>
                  </div>
                </dl>
                <ol className="trace-events">
                  {selectedTrace.events.map((event) => (
                    <li key={event.sequence}>
                      <span>{event.sequence}</span>
                      <div>
                        <strong>{event.stage.replaceAll("_", " ")}</strong>
                        <small>
                          {event.actor.replaceAll("_", " ")} · {event.outcome} ·
                          +{event.offset_ms.toFixed(3)} ms
                        </small>
                      </div>
                    </li>
                  ))}
                </ol>
              </div>
            ) : null}
          </section>

          <section className="panel metric-definitions">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Interpretation contract</p>
                <h2>Metric definitions</h2>
              </div>
            </div>
            <dl>
              {data.definitions.map((item) => (
                <div key={item.key}>
                  <dt>{item.label}</dt>
                  <dd>{item.definition}</dd>
                  <small>{item.unit}</small>
                </div>
              ))}
            </dl>
          </section>
        </>
      ) : null}
    </div>
  );
}
