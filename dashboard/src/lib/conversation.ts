// What an entry, such as an agent call, holds of a conversation: its system
// prompt and its messages, where the entity's conversation in GET
// /analytics/<entity>/schema says. Read from the entry's details.

import type { Conversation } from "./api";

// The value at a path: a field of the details, then keys into its value,
// such as model_input/user. null when it is not there.
function at(details: Record<string, unknown>, path: string): unknown {
  const [field, ...keys] = path.split("/");
  let value: unknown = details[field];
  for (const key of keys) {
    if (typeof value !== "object" || value === null) {
      return null;
    }
    value = (value as Record<string, unknown>)[key];
  }
  return value ?? null;
}

function asText(value: unknown): string | null {
  if (value === null || value === undefined || value === "") {
    return null;
  }
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

export function systemPrompt(conversation: Conversation | null, details: Record<string, unknown> | undefined): string | null {
  if (!conversation?.system || !details) {
    return null;
  }
  const text = asText(at(details, conversation.system));
  return text === null ? null : prettyText(text);
}

// The messages, each headed by its number and role, as the source's message
// history shows them. null when the entry has none.
export function messageHistory(conversation: Conversation | null, details: Record<string, unknown> | undefined): string | null {
  if (!conversation || !details) {
    return null;
  }
  const messages = conversation.messages
    .map((message) => ({ role: message.role, text: asText(at(details, message.path)) }))
    .filter((message): message is { role: string; text: string } => message.text !== null);
  if (messages.length === 0) {
    return null;
  }
  return messages.map((m, index) => `[${index + 1}] ${m.role.toUpperCase()}\n${prettyText(m.text)}`).join("\n\n---\n\n");
}

// The index of the bracket that closes the one at start, { or [, skipping
// brackets inside quoted strings. -1 when it is never closed.
function closing(text: string, start: number): number {
  const open = text[start];
  const close = open === "{" ? "}" : "]";
  let depth = 0;
  let quoted = false;
  let escaped = false;
  for (let i = start; i < text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (escaped) {
        escaped = false;
      } else if (char === "\\") {
        escaped = true;
      } else if (char === '"') {
        quoted = false;
      }
    } else if (char === '"') {
      quoted = true;
    } else if (char === open) {
      depth += 1;
    } else if (char === close) {
      depth -= 1;
      if (depth === 0) {
        return i;
      }
    }
  }
  return -1;
}

// Prompts and answers are text with JSON in it, such as a schema or the
// model's answer: each {...} or [...] that is JSON is pretty printed, the
// rest left as it is.
export function prettyText(text: string): string {
  let result = "";
  let i = 0;
  while (i < text.length) {
    const char = text[i];
    if (char === "{" || char === "[") {
      const end = closing(text, i);
      if (end !== -1) {
        try {
          result += JSON.stringify(JSON.parse(text.slice(i, end + 1)), null, 2);
          i = end + 1;
          continue;
        } catch {
          // Not JSON: copy the bracket as text.
        }
      }
    }
    result += char;
    i += 1;
  }
  return result;
}
