import { createInterface } from "node:readline";
import { applyEvent, emptyTurn } from "../frontend/src/components/ask/askRun";
import { historyBefore } from "../frontend/src/lib/askHistory";
import { answerSteps, buildTurnModel } from "../frontend/src/lib/askModel";

const turns: Parameters<typeof historyBefore>[0] = [];

for await (const line of createInterface({ input: process.stdin })) {
  const command = JSON.parse(line);
  if (command.reset) turns.length = 0;
  if (!command.record) {
    console.log(JSON.stringify({
      history: historyBefore(turns),
      tokensUsed: turns.reduce((total, turn) => total + (turn.result?.usage?.question_tokens || 0), 0),
    }));
    continue;
  }
  const { id, question, mode, events } = command.record;
  let turn = emptyTurn(id, question, mode);
  for (const event of events) turn = applyEvent(turn, event);
  turn = applyEvent(turn, { type: "end", data: null });
  turns.push(turn);
  const model = buildTurnModel(turn);
  const { graph, chart, tables } = model.evidence;
  const answering = answerSteps(turn.steps);
  const chartCandidates = answering.filter((step) => step.chart?.type);
  const last = chartCandidates.at(-1);
  const chartSteps = chart.kind === "none" || !last ? []
    : chart.kind === "bars" ? chartCandidates.filter((step) => step.chart?.type === "bars"
        && step.chart?.value === last.chart?.value).slice(-chart.panels.length).map((step) => step.step)
    : [last.step];
  console.log(JSON.stringify({
    edgeCount: graph?.edges.length || 0,
    intraColumn: graph?.edges.filter((edge) => edge.source.column === edge.target.column).length || 0,
    graphNodes: graph?.nodes.map((node) => node.id) || [],
    graphEdgeIds: graph?.edges.map((edge) => edge.id) || [],
    graphMode: graph?.mode,
    answerSteps: answering.map((step) => step.step),
    chartKind: chart.kind,
    chartSteps,
    tableSteps: tables.map((table) => table.step),
  }));
}
