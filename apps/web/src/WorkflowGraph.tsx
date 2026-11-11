import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";

import type { WorkflowNode } from "./types";
import "@xyflow/react/dist/style.css";

type WorkflowGraphNode = Node<WorkflowNode, "workflow">;

const positions: Record<string, { x: number; y: number }> = {
  supervisor: { x: 315, y: 10 },
  payment_investigator: { x: 10, y: 120 },
  order_investigator: { x: 315, y: 120 },
  inventory_investigator: { x: 620, y: 120 },
  planner: { x: 315, y: 230 },
  policy_risk_check: { x: 315, y: 340 },
  executor: { x: 315, y: 450 },
  verifier: { x: 315, y: 560 },
};

const edgePairs = [
  ["supervisor", "payment_investigator"],
  ["supervisor", "order_investigator"],
  ["supervisor", "inventory_investigator"],
  ["payment_investigator", "planner"],
  ["order_investigator", "planner"],
  ["inventory_investigator", "planner"],
  ["planner", "policy_risk_check"],
  ["policy_risk_check", "executor"],
  ["executor", "verifier"],
] as const;

function WorkflowCard({ data }: NodeProps<WorkflowGraphNode>) {
  return (
    <div className={`flow-node flow-node--${data.status}`}>
      <Handle type="target" position={Position.Top} />
      <span className="flow-node__signal" aria-hidden="true" />
      <div>
        <strong>{data.label}</strong>
        <span>{data.status.replaceAll("_", " ")}</span>
      </div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

const nodeTypes = { workflow: WorkflowCard };

export function WorkflowGraph({ workflow }: { workflow: WorkflowNode[] }) {
  const nodes: WorkflowGraphNode[] = workflow.map((item) => ({
    id: item.id,
    type: "workflow",
    position: positions[item.id] ?? { x: 0, y: 0 },
    data: item,
  }));
  const edges: Edge[] = edgePairs.map(([source, target]) => ({
    id: `${source}-${target}`,
    source,
    target,
    animated: workflow.find((node) => node.id === target)?.status === "running",
    markerEnd: { type: MarkerType.ArrowClosed, color: "#52657d" },
    style: { stroke: "#52657d", strokeWidth: 1.5 },
  }));

  return (
    <div className="workflow-visualization">
      <ol className="workflow-status-list" aria-label="Workflow node status">
        {workflow.map((item) => (
          <li
            key={item.id}
            className={`workflow-status workflow-status--${item.status}`}
          >
            <span aria-hidden="true" />
            <strong>{item.label}</strong>
            <small>{item.status.replaceAll("_", " ")}</small>
          </li>
        ))}
      </ol>
      <div className="workflow-canvas" aria-label="Agent workflow graph">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.16 }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          minZoom={0.55}
          maxZoom={1.25}
          proOptions={{ hideAttribution: true }}
        >
          <Background color="#243249" gap={24} size={1} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
    </div>
  );
}
