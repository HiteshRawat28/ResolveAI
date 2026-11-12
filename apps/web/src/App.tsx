import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  controlWorkflow,
  decideApproval,
  getIncident,
  launchScenario,
  listIncidents,
  listApprovals,
  streamIncident,
} from "./api";
import type { Approval, IncidentDetail, IncidentSummary } from "./types";
import { WorkflowGraph } from "./WorkflowGraph";

const BenchmarkDashboard = lazy(() =>
  import("./BenchmarkDashboard").then((module) => ({
    default: module.BenchmarkDashboard,
  })),
);

const terminalStatuses = new Set(["resolved", "failed", "needs_review"]);

function relativeTime(value: string) {
  const seconds = Math.round((new Date(value).getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (Math.abs(seconds) < 60) return formatter.format(seconds, "second");
  return formatter.format(Math.round(seconds / 60), "minute");
}

function shortId(value: unknown) {
  return typeof value === "string" ? value.slice(0, 8) : "—";
}

function StateCard({
  title,
  state,
}: {
  title: string;
  state: Record<string, unknown>;
}) {
  const payment = state.payment as Record<string, unknown> | null | undefined;
  const orders =
    (state.orders as Array<Record<string, unknown>> | undefined) ?? [];
  const notification = state.notification as
    Record<string, unknown> | null | undefined;
  return (
    <article className="state-card">
      <div className="section-heading section-heading--compact">
        <h3>{title}</h3>
        <span>
          {state.available === false ? "Unavailable" : "Authoritative"}
        </span>
      </div>
      <dl className="state-grid">
        <div>
          <dt>Payment</dt>
          <dd>{String(payment?.status ?? "not observed")}</dd>
          <small>{shortId(payment?.id)}</small>
        </div>
        <div>
          <dt>Active orders</dt>
          <dd>{orders.length}</dd>
          <small>{orders.length ? shortId(orders[0].id) : "none"}</small>
        </div>
        <div>
          <dt>Notification</dt>
          <dd>{String(notification?.status ?? "not sent")}</dd>
          <small>{shortId(notification?.id)}</small>
        </div>
      </dl>
    </article>
  );
}

function IncidentList({
  incidents,
  selected,
  onSelect,
}: {
  incidents: IncidentSummary[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  if (!incidents.length) {
    return (
      <div className="empty-state">
        <span aria-hidden="true">◇</span>
        <strong>No incidents in queue</strong>
        <p>Launch the recovery scenario to create an incident.</p>
      </div>
    );
  }
  return (
    <ul className="incident-list">
      {incidents.map((incident) => (
        <li key={incident.id}>
          <button
            className={selected === incident.id ? "is-selected" : ""}
            onClick={() => onSelect(incident.id)}
            type="button"
          >
            <span className={`severity severity--${incident.severity}`} />
            <span className="incident-list__body">
              <strong>{incident.title}</strong>
              <small>
                {shortId(incident.id)} · {relativeTime(incident.updated_at)}
              </small>
            </span>
            <span className={`pill pill--${incident.status}`}>
              {incident.status.replaceAll("_", " ")}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function DetailSkeleton() {
  return (
    <div className="detail-skeleton" aria-label="Loading incident detail">
      <div />
      <div />
      <div />
    </div>
  );
}

function IncidentWorkspace({
  detail,
  onControl,
  onApproval,
}: {
  detail: IncidentDetail;
  onControl: (action: "pause" | "resume" | "cancel") => Promise<void>;
  onApproval: (
    approvalId: string,
    action: "approve" | "reject" | "request-changes",
    comment: string,
  ) => Promise<void>;
}) {
  const planActions =
    (detail.resolution_plan?.actions as
      Array<Record<string, unknown>> | undefined) ?? [];
  const verificationPassed = detail.verification_results.filter(
    (result) => result.passed === true,
  ).length;
  const isTerminal = terminalStatuses.has(detail.incident.status);
  const [approvalComment, setApprovalComment] = useState("");
  return (
    <div className="workspace" data-testid="incident-workspace">
      <header className="incident-header">
        <div>
          <p className="eyebrow">Incident {shortId(detail.incident.id)}</p>
          <h1>{detail.incident.title}</h1>
          <p>
            Scenario <strong>{String(detail.scenario.id ?? "manual")}</strong> ·
            Seed {String(detail.scenario.seed ?? "—")}
          </p>
        </div>
        <div className="incident-status">
          <span
            className={`status-orb status-orb--${detail.incident.status}`}
          />
          <div>
            <small>Resolution state</small>
            <strong>{detail.incident.status.replaceAll("_", " ")}</strong>
          </div>
        </div>
      </header>

      {detail.workflow_recovery ? (
        <section
          className="recovery-strip"
          aria-label="Workflow recovery status"
        >
          <div>
            <p className="eyebrow">Durable execution</p>
            <strong>
              {detail.workflow_recovery.status.replaceAll("_", " ")}
            </strong>
            <small>
              Checkpoint {shortId(detail.workflow_recovery.checkpoint_id)} ·
              Node {detail.workflow_recovery.current_node ?? "queued"} · Attempt{" "}
              {detail.workflow_recovery.attempt_count}/
              {detail.workflow_recovery.max_attempts}
            </small>
          </div>
          <div className="recovery-actions">
            {detail.workflow_recovery.status === "paused" ? (
              <button type="button" onClick={() => void onControl("resume")}>
                Resume
              </button>
            ) : (
              <button
                type="button"
                disabled={isTerminal}
                onClick={() => void onControl("pause")}
              >
                Pause
              </button>
            )}
            <button
              type="button"
              className="danger-button"
              disabled={isTerminal}
              onClick={() => void onControl("cancel")}
            >
              Cancel
            </button>
          </div>
        </section>
      ) : null}

      {detail.approval ? (
        <section
          className="panel approval-review"
          aria-label="Resolution plan review"
        >
          <div className="section-heading">
            <div>
              <p className="eyebrow">Human approval boundary</p>
              <h2>Resolution plan review</h2>
            </div>
            <span className={`pill pill--${detail.approval.status}`}>
              {detail.approval.status.replaceAll("_", " ")}
            </span>
          </div>
          <div className="approval-review__grid">
            <div>
              <strong>Why review is required</strong>
              <ul className="risk-list">
                {detail.approval.risk_reasons.map((reason, index) => (
                  <li key={String(reason.code ?? index)}>
                    <span>{String(reason.code).replaceAll("_", " ")}</span>
                    <small>
                      {String(reason.explanation ?? "Policy review required")}
                    </small>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Immutable plan binding</strong>
              <dl className="approval-meta">
                <div>
                  <dt>Version</dt>
                  <dd>{detail.approval.plan_version}</dd>
                </div>
                <div>
                  <dt>Plan hash</dt>
                  <dd>{shortId(detail.approval.plan_hash)}</dd>
                </div>
                <div>
                  <dt>Expires</dt>
                  <dd>
                    {detail.approval.expires_at
                      ? relativeTime(detail.approval.expires_at)
                      : "never"}
                  </dd>
                </div>
              </dl>
            </div>
          </div>
          {detail.approval.status === "pending" ? (
            <div className="approval-decision">
              <label htmlFor="approval-comment">Decision note</label>
              <textarea
                id="approval-comment"
                value={approvalComment}
                onChange={(event) => setApprovalComment(event.target.value)}
                placeholder="Record the rationale for this decision"
              />
              <div>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() =>
                    void onApproval(
                      detail.approval!.id,
                      "request-changes",
                      approvalComment,
                    )
                  }
                >
                  Request changes
                </button>
                <button
                  type="button"
                  className="danger-button"
                  onClick={() =>
                    void onApproval(
                      detail.approval!.id,
                      "reject",
                      approvalComment,
                    )
                  }
                >
                  Reject
                </button>
                <button
                  type="button"
                  className="approve-button"
                  onClick={() =>
                    void onApproval(
                      detail.approval!.id,
                      "approve",
                      approvalComment,
                    )
                  }
                >
                  Approve plan
                </button>
              </div>
            </div>
          ) : null}
          <ol className="approval-history" aria-label="Approval audit history">
            {detail.approval.history.map((event) => (
              <li key={String(event.id)}>
                <strong>{String(event.action).replaceAll("-", " ")}</strong>
                <small>{String(event.to_status).replaceAll("_", " ")}</small>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      <section className="metrics" aria-label="Incident summary">
        <article>
          <span>Evidence</span>
          <strong>{detail.evidence.length}</strong>
          <small>authoritative observations</small>
        </article>
        <article>
          <span>Tool calls</span>
          <strong>{detail.tool_executions.length}</strong>
          <small>typed and audited</small>
        </article>
        <article>
          <span>Invariants</span>
          <strong>
            {detail.invariants.length ? detail.invariants.length : "Clear"}
          </strong>
          <small>
            {detail.invariants.length ? "requires review" : "zero violations"}
          </small>
        </article>
        <article>
          <span>Verification</span>
          <strong>
            {verificationPassed}/{detail.verification_results.length}
          </strong>
          <small>checks passed</small>
        </article>
      </section>

      <section className="panel workflow-panel" id="workflow">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Live orchestration</p>
            <h2>Agent workflow</h2>
          </div>
          <span className="live-indicator">
            <i /> {isTerminal ? "Complete" : "Streaming"}
          </span>
        </div>
        <WorkflowGraph workflow={detail.workflow_nodes} />
      </section>

      <section className="two-column">
        <div className="panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Auditable facts</p>
              <h2>Evidence</h2>
            </div>
            <span>{detail.evidence.length} records</span>
          </div>
          {detail.evidence.length ? (
            <ol className="evidence-list">
              {detail.evidence.map((item, index) => (
                <li key={String(item.id ?? index)}>
                  <span>{String(index + 1).padStart(2, "0")}</span>
                  <div>
                    <strong>
                      {String(item.source ?? "structured evidence")}
                    </strong>
                    <p>{String(item.id ?? "authoritative observation")}</p>
                    <small>{String(item.node ?? "system")}</small>
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <p className="panel-empty">
              Investigation evidence will appear here.
            </p>
          )}
        </div>
        <div className="panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Controlled execution</p>
              <h2>Resolution plan</h2>
            </div>
            <span>{String(detail.resolution_plan?.status ?? "pending")}</span>
          </div>
          {planActions.length ? (
            <ol className="plan-list">
              {planActions.map((action, index) => (
                <li key={`${String(action.tool)}-${index}`}>
                  <span>{index + 1}</span>
                  <div>
                    <strong>{String(action.tool).replaceAll("_", " ")}</strong>
                    <small>Policy checked · Idempotent mutation</small>
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <p className="panel-empty">No remediation actions proposed yet.</p>
          )}
        </div>
      </section>

      <section
        className="panel sources-panel"
        aria-label="Agent grounding sources"
      >
        <div className="section-heading">
          <div>
            <p className="eyebrow">Untrusted reference data</p>
            <h2>Grounding sources</h2>
          </div>
          <span>{detail.sources.length} citations</span>
        </div>
        {detail.sources.length ? (
          <ol className="source-list">
            {detail.sources.map((source) => (
              <li key={source.id}>
                <div className="source-list__heading">
                  <div>
                    <strong>{source.title}</strong>
                    <small>
                      {source.source_id} · v{source.version}
                    </small>
                  </div>
                  <span>Untrusted data</span>
                </div>
                <p>{source.excerpt}</p>
                <div className="source-list__meta">
                  <span>{source.category.replaceAll("_", " ")}</span>
                  <span>{source.agent_role.replaceAll("_", " ")}</span>
                  <span>Hybrid {source.hybrid_score.toFixed(4)}</span>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <p className="panel-empty">
            No relevant knowledge source was found. Agents continue only from
            authoritative business evidence.
          </p>
        )}
      </section>

      <section className="panel">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Authoritative comparison</p>
            <h2>Before / after business state</h2>
          </div>
          <span>Simulator source of truth</span>
        </div>
        <div className="state-comparison">
          <StateCard title="Before resolution" state={detail.before_state} />
          <div className="state-arrow" aria-hidden="true">
            →
          </div>
          <StateCard title="Current state" state={detail.after_state} />
        </div>
      </section>

      <section className="two-column two-column--timeline" id="policy">
        <div className="panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Execution ledger</p>
              <h2>Tool timeline</h2>
            </div>
          </div>
          {detail.tool_executions.length ? (
            <ol className="timeline">
              {detail.tool_executions.map((execution, index) => (
                <li key={String(execution.id ?? index)}>
                  <i
                    className={`timeline__dot timeline__dot--${String(execution.status)}`}
                  />
                  <div>
                    <strong>
                      {String(execution.tool).replaceAll("_", " ")}
                    </strong>
                    <small>
                      {String(execution.status)} ·{" "}
                      {String(execution.attempts ?? 1)} attempt(s)
                    </small>
                  </div>
                  <time>{shortId(execution.id)}</time>
                </li>
              ))}
            </ol>
          ) : (
            <p className="panel-empty">No tools have been invoked.</p>
          )}
        </div>
        <div className="panel invariant-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Deterministic safeguards</p>
              <h2>Invariant status</h2>
            </div>
          </div>
          {detail.invariants.length ? (
            <ul className="violation-list">
              {detail.invariants.map((violation, index) => (
                <li key={String(violation.code ?? index)}>
                  <strong>{String(violation.code)}</strong>
                  <span>{String(violation.status)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="clear-state">
              <span aria-hidden="true">✓</span>
              <strong>All invariants hold</strong>
              <p>No policy or business-state violations detected.</p>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

export function App() {
  const [view, setView] = useState<"incidents" | "benchmarks">("incidents");
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [launching, setLaunching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [seed, setSeed] = useState(7319);
  const [approvals, setApprovals] = useState<Approval[]>([]);

  const loadIncidents = useCallback(async (signal?: AbortSignal) => {
    try {
      const records = await listIncidents(signal);
      const approvalRecords = await listApprovals(signal);
      setIncidents(records);
      setApprovals(approvalRecords);
      setSelectedId((current) => current ?? records[0]?.id ?? null);
      setError(null);
    } catch (caught) {
      if (!(caught instanceof DOMException && caught.name === "AbortError"))
        setError(
          caught instanceof Error ? caught.message : "Could not load incidents",
        );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => void loadIncidents(controller.signal));
    return () => controller.abort();
  }, [loadIncidents]);

  useEffect(() => {
    if (!selectedId) return;
    const controller = new AbortController();
    void getIncident(selectedId, controller.signal)
      .then((next) => {
        setDetail(next);
        setError(null);
        if (!terminalStatuses.has(next.incident.status))
          return streamIncident(selectedId, setDetail, controller.signal);
      })
      .then(() => loadIncidents(controller.signal))
      .catch((caught: unknown) => {
        if (!(caught instanceof DOMException && caught.name === "AbortError"))
          setError(
            caught instanceof Error ? caught.message : "Live update failed",
          );
      });
    return () => controller.abort();
  }, [loadIncidents, selectedId]);

  const selectedIncident = useMemo(
    () => incidents.find((incident) => incident.id === selectedId),
    [incidents, selectedId],
  );

  function selectIncident(id: string) {
    setDetail(null);
    setSelectedId(id);
  }

  async function handleLaunch() {
    setLaunching(true);
    setError(null);
    try {
      const launched = await launchScenario(seed);
      selectIncident(launched.incident_id);
      await loadIncidents();
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Scenario launch failed",
      );
    } finally {
      setLaunching(false);
    }
  }

  async function handleWorkflowControl(action: "pause" | "resume" | "cancel") {
    if (!selectedId) return;
    setError(null);
    try {
      await controlWorkflow(selectedId, action);
      setDetail(await getIncident(selectedId));
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Workflow control failed",
      );
    }
  }

  async function handleApproval(
    approvalId: string,
    action: "approve" | "reject" | "request-changes",
    comment: string,
  ) {
    setError(null);
    try {
      const decision = await decideApproval(approvalId, action, comment);
      setApprovals(await listApprovals());
      setDetail(await getIncident(decision.incident_id));
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Approval decision failed",
      );
    }
  }

  return (
    <div className={`app-shell app-shell--${view}`}>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">
            R
          </span>
          <div>
            <strong>ResolveAI</strong>
            <small>Operations control</small>
          </div>
        </div>
        <nav aria-label="Primary navigation">
          <button
            className={view === "incidents" ? "active" : ""}
            type="button"
            onClick={() => setView("incidents")}
          >
            <span>⌁</span> Incidents
          </button>
          <button
            className={view === "benchmarks" ? "active" : ""}
            type="button"
            onClick={() => setView("benchmarks")}
          >
            <span>▦</span> Benchmarks
          </button>
          <a href="#workflow">
            <span>◇</span> Workflows
          </a>
          <a href="#policy">
            <span>⌾</span> Policy monitor
          </a>
          <a href="#approvals">
            <span>✓</span> Approvals
          </a>
        </nav>
        <div className="environment-card">
          <span>
            <i /> Systems operational
          </span>
          <small>Local demo · Alpha Shop</small>
        </div>
      </aside>
      {view === "incidents" ? (
        <section className="incident-rail" id="incidents">
          <header>
            <div>
              <p className="eyebrow">Operations queue</p>
              <h2>Incidents</h2>
            </div>
            <span>{incidents.length}</span>
          </header>
          <div className="launcher">
            <label htmlFor="scenario-seed">Scenario seed</label>
            <div>
              <input
                id="scenario-seed"
                type="number"
                value={seed}
                onChange={(event) => setSeed(Number(event.target.value))}
              />
              <button
                type="button"
                disabled={launching}
                onClick={() => void handleLaunch()}
              >
                {launching ? "Launching…" : "Launch scenario"}
              </button>
            </div>
            <small>Payment captured · order missing</small>
          </div>
          <section
            className="approval-inbox"
            id="approvals"
            aria-label="Approval inbox"
          >
            <header>
              <div>
                <p className="eyebrow">Human review</p>
                <h3>Approval inbox</h3>
              </div>
              <span>
                {approvals.filter((item) => item.status === "pending").length}
              </span>
            </header>
            {approvals.length ? (
              <ul>
                {approvals.map((approval) => (
                  <li key={approval.id}>
                    <button
                      type="button"
                      onClick={() => selectIncident(approval.incident_id)}
                    >
                      <strong>{approval.incident_title}</strong>
                      <small>
                        {approval.risk_reasons
                          .map((item) => String(item.code))
                          .join(" · ")}
                      </small>
                      <span className={`pill pill--${approval.status}`}>
                        {approval.status.replaceAll("_", " ")}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p>No plans awaiting review.</p>
            )}
          </section>
          {loading ? (
            <DetailSkeleton />
          ) : (
            <IncidentList
              incidents={incidents}
              selected={selectedId}
              onSelect={selectIncident}
            />
          )}
        </section>
      ) : null}
      <main className="main-content">
        <div className="topbar">
          <span>
            <i />{" "}
            {view === "incidents" ? "Live tenant feed" : "Evaluation telemetry"}
          </span>
          <div className="operator">AO</div>
        </div>
        {error && view === "incidents" ? (
          <div className="error-banner" role="alert">
            <div>
              <strong>Console connection issue</strong>
              <p>{error}</p>
            </div>
            <button type="button" onClick={() => void loadIncidents()}>
              Retry
            </button>
          </div>
        ) : null}
        {view === "benchmarks" ? (
          <Suspense fallback={<DetailSkeleton />}>
            <BenchmarkDashboard />
          </Suspense>
        ) : (
          <div aria-live="polite">
            {selectedId && !detail ? <DetailSkeleton /> : null}
            {detail ? (
              <IncidentWorkspace
                detail={detail}
                onControl={handleWorkflowControl}
                onApproval={handleApproval}
              />
            ) : null}
            {!detail && !selectedId ? (
              <div className="welcome-state">
                <span aria-hidden="true">⌁</span>
                <h1>Resolution workspace</h1>
                <p>
                  Select an incident or launch a scenario to observe
                  deterministic recovery.
                </p>
              </div>
            ) : null}
          </div>
        )}
        {selectedIncident && view === "incidents" ? (
          <span className="sr-only">Selected {selectedIncident.title}</span>
        ) : null}
      </main>
    </div>
  );
}
