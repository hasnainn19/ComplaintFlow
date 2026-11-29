"use client";

import "@xyflow/react/dist/style.css";

import {
  BaseEdge,
  type Edge,
  type EdgeProps,
  getBezierPath,
  Handle,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import { useEffect, useRef } from "react";

import type { Stats } from "@/lib/api";
import { formatCount } from "@/lib/format";
import type { LiveEvent } from "@/lib/live";

export type EdgeId =
  | "intake-kafka"
  | "kafka-classifier"
  | "kafka-enrichment"
  | "classifier-postgres"
  | "classifier-review"
  | "enrichment-postgres"
  | "review-postgres";

/** The arrows each event travels along, so the diagram shows where it happened. */
export const EVENT_EDGES: Record<LiveEvent["name"], EdgeId[]> = {
  received: ["intake-kafka", "kafka-classifier", "kafka-enrichment"],
  classified: ["classifier-postgres"],
  review: ["classifier-postgres", "classifier-review"],
  enriched: ["enrichment-postgres"],
  reviewed: ["review-postgres"],
};

type StageData = { title: string; detail: string; count?: { value: number; unit: string } };
type StageNode = Node<StageData, "stage">;
type PulseEdge = Edge<{ pulse: number }, "pulse">;

const SIDES = [
  { id: "left", position: Position.Left, type: "target" },
  { id: "right", position: Position.Right, type: "source" },
  { id: "top", position: Position.Top, type: "target" },
  { id: "bottom", position: Position.Bottom, type: "source" },
] as const;

function StageBox({ data }: NodeProps<StageNode>) {
  return (
    <div className="w-44 rounded-lg border border-foreground/15 bg-background px-3 py-2 text-left shadow-sm">
      <p className="text-sm font-medium text-foreground">{data.title}</p>
      <p className="text-xs text-foreground/60">{data.detail}</p>
      {data.count && (
        <p className="mt-1 text-foreground">
          <span className="text-lg font-semibold tabular-nums">{formatCount(data.count.value)}</span>{" "}
          <span className="text-xs text-foreground/60">{data.count.unit}</span>
        </p>
      )}

      {/* Connection points for the arrows, kept invisible */}
      {SIDES.map((side) => (
        <Handle key={side.id} id={side.id} type={side.type} position={side.position} className="!opacity-0" />
      ))}
    </div>
  );
}

function PulseArrow({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data }: EdgeProps<PulseEdge>) {
  const [path] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });

  return (
    <>
      <BaseEdge path={path} style={{ stroke: "var(--chart-axis)", strokeWidth: 1.5 }} />
      {/* A new key for every event replaces the dot, which starts its trip again */}
      {data && data.pulse > 0 && <Pulse key={data.pulse} path={path} />}
    </>
  );
}

function Pulse({ path }: { path: string }) {
  const move = useRef<SVGAnimateMotionElement>(null);
  const fade = useRef<SVGAnimateElement>(null);

  // An animation added after the page loaded has to be started by hand
  useEffect(() => {
    move.current?.beginElement();
    fade.current?.beginElement();
  }, []);

  return (
    <circle r={4} fill="var(--chart-1)" stroke="var(--background)" strokeWidth={2} opacity={0}>
      <animateMotion ref={move} dur="0.8s" begin="indefinite" path={path} fill="freeze" />
      <animate ref={fade} attributeName="opacity" values="1;1;0" dur="0.8s" begin="indefinite" fill="freeze" />
    </circle>
  );
}

const nodeTypes = { stage: StageBox };
const edgeTypes = { pulse: PulseArrow };

function stageNodes(stats: Stats): StageNode[] {
  const stage = (id: string, x: number, y: number, data: StageData): StageNode => ({
    id,
    type: "stage",
    position: { x, y },
    data,
  });

  return [
    stage("intake", 0, 60, { title: "Intake", detail: "API, samples and demo feed" }),
    stage("kafka", 230, 60, { title: "Kafka", detail: "complaints.raw" }),
    stage("classifier", 480, 0, {
      title: "Classifier",
      detail: "Fine-tuned ModernBERT",
      count: { value: stats.classified, unit: "classified" },
    }),
    stage("enrichment", 480, 130, {
      title: "Enrichment",
      detail: `LLM calls today: ${formatCount(stats.llm_calls_today)} / ${formatCount(stats.llm_daily_cap)}`,
      count: { value: stats.enriched, unit: "summarised" },
    }),
    stage("review", 730, 0, {
      title: "Review",
      detail: "Low-confidence answers",
      count: { value: stats.needs_review, unit: "waiting" },
    }),
    stage("postgres", 730, 130, {
      title: "Postgres",
      detail: "Results and summaries",
      count: { value: stats.complaints, unit: "complaints" },
    }),
  ];
}

const ARROWS: { id: EdgeId; source: string; target: string; sourceHandle?: string; targetHandle?: string }[] = [
  { id: "intake-kafka", source: "intake", target: "kafka" },
  { id: "kafka-classifier", source: "kafka", target: "classifier" },
  { id: "kafka-enrichment", source: "kafka", target: "enrichment" },
  { id: "classifier-review", source: "classifier", target: "review" },
  { id: "classifier-postgres", source: "classifier", target: "postgres" },
  { id: "enrichment-postgres", source: "enrichment", target: "postgres" },
  { id: "review-postgres", source: "review", target: "postgres", sourceHandle: "bottom", targetHandle: "top" },
];

type Props = {
  stats: Stats;
  /** How many events have passed along each arrow so far. */
  pulses: Partial<Record<EdgeId, number>>;
};

export function PipelineDiagram({ stats, pulses }: Props) {
  const edges: PulseEdge[] = ARROWS.map((arrow) => ({
    sourceHandle: "right",
    targetHandle: "left",
    ...arrow,
    type: "pulse",
    data: { pulse: pulses[arrow.id] ?? 0 },
  }));

  return (
    <div className="h-72 rounded-xl border border-foreground/10">
      <ReactFlow
        nodes={stageNodes(stats)}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        style={{ background: "transparent" }}
        fitView
        // A picture, not an editor: nothing can be moved, selected, panned or zoomed
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        panOnDrag={false}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        preventScrolling={false}
        proOptions={{ hideAttribution: true }}
      />
    </div>
  );
}
