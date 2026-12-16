"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";

// The fields a table can show, as a tree by the parts of their names, such
// as metrics, then data, then duration_ms. A node is checked when all its
// fields are columns, half checked when some are. Checking a node adds its
// fields as columns, in the tree's order, after those already shown;
// unchecking removes them.

type Node = { name: string; path: string; children: Node[]; fields: string[] };

function build(groups: { name: string; fields: string[] }[]): Node {
  const root: Node = { name: "", path: "", children: [], fields: [] };
  for (const group of groups) {
    const top: Node = { name: group.name, path: group.name, children: [], fields: [] };
    root.children.push(top);
    for (const field of group.fields) {
      let node = top;
      node.fields.push(field);
      const parts = field.split("/");
      parts.forEach((part, index) => {
        const path = `${node.path}/${part}`;
        let child = node.children.find((c) => c.path === path);
        if (!child) {
          child = { name: index === parts.length - 1 ? part : `${part}/`, path, children: [], fields: [] };
          node.children.push(child);
        }
        child.fields.push(field);
        node = child;
      });
    }
    root.fields.push(...top.fields);
  }
  return root;
}

export function ColumnTree({
  groups,
  columns,
  onChange,
}: {
  // The fields by kind, such as metadata and metrics.
  groups: { name: string; fields: string[] }[];
  // The columns shown, in order.
  columns: string[];
  onChange: (columns: string[]) => void;
}) {
  const root = build(groups);
  const toggle = (node: Node) => {
    const all = node.fields.every((f) => columns.includes(f));
    onChange(
      all
        ? columns.filter((c) => !node.fields.includes(c))
        : [...columns, ...node.fields.filter((f) => !columns.includes(f))],
    );
  };
  return (
    <div>
      {root.children.map((node) => (
        <TreeNode key={node.path} node={node} level={0} columns={columns} onToggle={toggle} />
      ))}
    </div>
  );
}

function TreeNode({
  node,
  level,
  columns,
  onToggle,
}: {
  node: Node;
  level: number;
  columns: string[];
  onToggle: (node: Node) => void;
}) {
  const [open, setOpen] = useState(level === 0);
  const shown = node.fields.filter((f) => columns.includes(f)).length;
  const state = shown === 0 ? "none" : shown === node.fields.length ? "all" : "partial";
  return (
    <div>
      <div className="flex items-center py-0.5 hover:bg-gray-100" style={{ paddingLeft: `${level * 16}px` }}>
        <div className="mr-1 w-4">
          {node.children.length > 0 && (
            <button onClick={() => setOpen(!open)} aria-label={open ? `Collapse ${node.name}` : `Expand ${node.name}`}>
              {open ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
            </button>
          )}
        </div>
        <button
          onClick={() => onToggle(node)}
          role="checkbox"
          aria-checked={state === "all" ? true : state === "partial" ? "mixed" : false}
          className="flex flex-1 items-center gap-1.5 text-left text-xs"
        >
          <Box state={state} />
          <span>{node.name}</span>
          {node.children.length > 0 && (
            <span className="text-[10px] text-gray-500">
              {shown} of {node.fields.length}
            </span>
          )}
        </button>
      </div>
      {open &&
        node.children.map((child) => (
          <TreeNode key={child.path} node={child} level={level + 1} columns={columns} onToggle={onToggle} />
        ))}
    </div>
  );
}

function Box({ state }: { state: "all" | "partial" | "none" }) {
  if (state === "all") {
    return <span className="h-3 w-3 shrink-0 rounded-sm border border-blue-700 bg-blue-700" />;
  }
  if (state === "partial") {
    return (
      <span className="relative h-3 w-3 shrink-0 overflow-hidden rounded-sm border border-blue-700">
        <span className="absolute inset-0 bg-blue-700" style={{ clipPath: "polygon(100% 100%, 100% 0, 0 0)" }} />
      </span>
    );
  }
  return <span className="h-3 w-3 shrink-0 rounded-sm border border-gray-400" />;
}
