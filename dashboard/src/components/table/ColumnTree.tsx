"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";

// The fields a table can show, as a tree by the parts of their names, such
// as metrics, then data, then duration_ms, each with its description. A
// field may also offer its parts as columns of their own, such as a
// metric's min or sum, under it. A node is checked when all its columns are
// shown, half checked when some are. Checking a node adds its columns, in
// the tree's order, after those already shown; unchecking removes them. A
// folder's columns are its fields, not their parts: checking metrics does
// not add every metric's min, max and sum.

export type TreeField = {
  field: string;
  description?: string;
  // Columns for parts of the field, such as latency_ms/max.
  parts?: { field: string; name: string; description: string }[];
};

type Node = {
  name: string;
  path: string;
  description?: string;
  children: Node[];
  // The columns this node checks.
  fields: string[];
};

function build(groups: { name: string; fields: TreeField[] }[]): Node[] {
  return groups.map((group) => {
    const top: Node = { name: group.name, path: group.name, children: [], fields: [] };
    for (const item of group.fields) {
      let node = top;
      node.fields.push(item.field);
      const parts = item.field.split("/");
      parts.forEach((part, index) => {
        const last = index === parts.length - 1;
        const path = `${node.path}/${part}${last ? "" : "/"}`;
        let child = node.children.find((c) => c.path === path);
        if (!child) {
          child = { name: last ? part : `${part}/`, path, children: [], fields: [] };
          node.children.push(child);
        }
        child.fields.push(item.field);
        node = child;
      });
      node.description = item.description;
      node.children = (item.parts ?? []).map((part) => ({
        name: part.name,
        path: `${node.path}#${part.name}`,
        description: part.description,
        children: [],
        fields: [part.field],
      }));
    }
    return top;
  });
}

export function ColumnTree({
  groups,
  columns,
  onChange,
}: {
  // The fields by kind, such as metadata and metrics.
  groups: { name: string; fields: TreeField[] }[];
  // The columns shown, in order.
  columns: string[];
  onChange: (columns: string[]) => void;
}) {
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
      {build(groups).map((node) => (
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
  const folder = node.fields.length > 1 || (node.children.length > 0 && node.name.endsWith("/")) || level === 0;
  return (
    <div>
      <div className="flex items-center py-0.5 hover:bg-gray-100" style={{ paddingLeft: `${level * 16}px` }}>
        <div className="mr-1 w-4 shrink-0">
          {node.children.length > 0 && (
            <button
              onClick={() => setOpen(!open)}
              aria-label={open ? `Collapse ${node.name}` : `Expand ${node.name}`}
              title={folder ? undefined : "Its parts as columns"}
            >
              {open ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
            </button>
          )}
        </div>
        <button
          onClick={() => onToggle(node)}
          role="checkbox"
          aria-checked={state === "all" ? true : state === "partial" ? "mixed" : false}
          className="flex min-w-0 flex-1 items-center gap-1.5 text-left text-xs"
        >
          <Box state={state} />
          <span className="shrink-0">{node.name}</span>
          {folder && node.fields.length > 1 && (
            <span className="shrink-0 text-[10px] text-gray-500">
              {shown} of {node.fields.length}
            </span>
          )}
          {node.description && (
            <span className="truncate text-[10px] text-gray-500" title={node.description}>
              {node.description}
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
