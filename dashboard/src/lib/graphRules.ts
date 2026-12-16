// The backend's rules for a graph and its lines, from SeriesGraph and
// SeriesLine in app/core/config.py. The backend answers 422 to a request
// with any graph that breaks one, which fails every graph of that request,
// so the dashboard checks them first: the graph editor applies only a graph
// that keeps them, and a view never asks for one that does not, such as a
// graph from an edited link.

import {
  AGGREGATES,
  NUMBER_AGGREGATES,
  RATIO_AGGREGATES,
  type SeriesGraph,
  type SeriesLine,
} from "./api";

const PARAMETER_ID = /^[a-z][a-z0-9_]*$/;
const GRANULARITIES = ["day", "week"];

// Split on separator outside parentheses, as the backend reads conditions.
function splitOutside(text: string, separator: string): string[] {
  const parts: string[] = [];
  let current = "";
  let depth = 0;
  for (const char of text) {
    if (char === "(") {
      depth += 1;
    } else if (char === ")") {
      depth -= 1;
    }
    if (char === separator && depth === 0) {
      parts.push(current);
      current = "";
    } else {
      current += char;
    }
  }
  parts.push(current);
  return parts;
}

// Whether the parentheses of a condition pair up, as the backend's
// split_outside_parentheses requires: no ) before its (, and none left open.
function balanced(text: string): boolean {
  let depth = 0;
  for (const char of text) {
    if (char === "(") {
      depth += 1;
    } else if (char === ")") {
      depth -= 1;
      if (depth < 0) {
        return false;
      }
    }
  }
  return depth === 0;
}

function lineProblems(line: SeriesLine): string[] {
  const name = line.label.trim() || "A line";
  const a = line.aggregate;
  const problems: string[] = [];
  if (!line.label.trim()) {
    problems.push("Every line needs a label.");
  }
  if (!AGGREGATES.includes(a)) {
    problems.push(`${name}: no aggregate ${String(a)}.`);
  }
  // Any field the backend gets, an empty one included.
  if ((a === "count" || a === "share") && line.field !== null && line.field !== undefined) {
    problems.push(`${name}: ${a} takes no field.`);
  }
  if (NUMBER_AGGREGATES.includes(a) && !line.field) {
    problems.push(`${name}: ${a} needs a field.`);
  }
  if ((a === "share") !== line.match.length > 0) {
    problems.push(a === "share" ? `${name}: share needs a match condition.` : `${name}: match goes with share.`);
  }
  if (a === "percentile") {
    const p = line.percentile;
    if (p === null || !Number.isFinite(p) || p < 0 || p > 100) {
      problems.push(`${name}: the percentile must be from 0 to 100.`);
    }
  } else if (line.percentile !== null) {
    problems.push(`${name}: percentile goes with aggregate percentile.`);
  }
  if (line.min_denominator !== null) {
    if (!RATIO_AGGREGATES.includes(a)) {
      problems.push(`${name}: min denominator goes with share or retention.`);
    } else if (!Number.isInteger(line.min_denominator) || line.min_denominator < 1) {
      problems.push(`${name}: the min denominator must be a whole number, 1 or more.`);
    }
  }
  const unbalanced = [...line.filters, ...line.match].filter((text) => !balanced(text));
  for (const text of unbalanced) {
    problems.push(`${name}: the parentheses of ${text} do not pair up.`);
  }
  // Parameters are found by splitting conditions at their parentheses.
  if (unbalanced.length === 0) {
    problems.push(...parameterProblems(line, name));
  }
  return problems;
}

function parameterProblems(line: SeriesLine, name: string): string[] {
  const problems: string[] = [];
  const ids = line.parameters.map((p) => p.id);
  if (new Set(ids).size !== ids.length) {
    problems.push(`${name}: parameter ids must differ.`);
  }
  const conditions = [...line.filters, ...line.match].flatMap((text) => splitOutside(text, ";"));
  for (const parameter of line.parameters) {
    if (!PARAMETER_ID.test(parameter.id)) {
      problems.push(`${name}: parameter id ${parameter.id || "(empty)"} must be lowercase letters, digits and _, starting with a letter.`);
      continue;
    }
    if (!Number.isFinite(parameter.value)) {
      problems.push(`${name}: parameter ${parameter.id} needs a number.`);
    }
    const using = conditions.filter((c) => c.includes(`{${parameter.id}}`));
    if (using.length === 0) {
      problems.push(`${name}: parameter ${parameter.id} is not used in a condition.`);
    }
    for (const condition of using) {
      const field = splitOutside(condition, ":")[0].trim();
      if (field !== parameter.metric) {
        problems.push(`${name}: parameter ${parameter.id} is a value of ${parameter.metric || "(no metric)"}, but its condition is on ${field}.`);
      }
    }
  }
  for (const condition of conditions) {
    for (const [, used] of condition.matchAll(/\{([a-z][a-z0-9_]*)\}/g)) {
      if (!ids.includes(used)) {
        problems.push(`${name}: no parameter ${used}.`);
      }
    }
  }
  return problems;
}

// What is wrong with a graph, by the backend's rules. Empty: it may be sent.
export function graphProblems(graph: SeriesGraph): string[] {
  const problems: string[] = [];
  if (!graph.id) {
    problems.push("The graph needs an id.");
  }
  if (!graph.title.trim()) {
    problems.push("The graph needs a title.");
  }
  if (!GRANULARITIES.includes(graph.granularity)) {
    problems.push(`No granularity ${String(graph.granularity)}.`);
  }
  if (graph.lines.length === 0) {
    problems.push("The graph needs a line.");
  }
  const labels = graph.lines.map((line) => line.label.trim());
  if (new Set(labels).size !== labels.length) {
    problems.push("Line labels must differ.");
  }
  problems.push(...graph.lines.flatMap(lineProblems));
  return [...new Set(problems)];
}
