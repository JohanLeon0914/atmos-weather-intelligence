export type Conversation = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type AgentToolTrace = {
  id: string;
  name: string;
  status: "succeeded" | "failed";
  arguments: Record<string, unknown>;
  result: Record<string, unknown>;
  duration_ms: number;
  error_code: string | null;
};

export type AgentRun = {
  id: string;
  status: "running" | "completed" | "failed";
  model: string;
  iterations: number;
  duration_ms: number | null;
  error_code: string | null;
  token_usage: Record<string, number> | null;
  tools: AgentToolTrace[];
};

export type AgentMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  run?: AgentRun;
};

export type AgentPage<T> = {
  count: number;
  next: number | null;
  previous: number | null;
  results: T[];
};

export type ConversationPage = AgentPage<Conversation> & {
  agent: { status: "available" | "unavailable"; model: string };
  csrf_token: string;
};

export type MessagePage = AgentPage<AgentMessage>;
export type RunResponse = {
  user_message: AgentMessage;
  assistant_message: AgentMessage | null;
  run: AgentRun;
  replayed: boolean;
};

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { credentials: "same-origin", ...init });
  const payload: unknown = await response.json();
  if (!response.ok && (typeof payload !== "object" || payload === null || !("run" in payload))) {
    const error = typeof payload === "object" && payload && "error" in payload
      ? (payload as { error?: { message?: string } }).error?.message
      : undefined;
    throw new Error(error ?? `Assistant request failed (${response.status}).`);
  }
  return payload as T;
}

export function fetchConversations(signal?: AbortSignal): Promise<ConversationPage> {
  return jsonRequest("/api/v1/conversations/?page_size=50", { signal });
}

export function createConversation(csrfToken: string): Promise<Conversation> {
  return jsonRequest("/api/v1/conversations/", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
    body: JSON.stringify({}),
  });
}

export function fetchMessages(id: string, signal?: AbortSignal): Promise<MessagePage> {
  return jsonRequest(`/api/v1/conversations/${encodeURIComponent(id)}/messages/?page_size=50&order=recent`, { signal });
}

export function sendMessage(
  id: string,
  content: string,
  csrfToken: string,
  clientMessageId: string,
): Promise<RunResponse> {
  return jsonRequest(`/api/v1/conversations/${encodeURIComponent(id)}/messages/`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
    body: JSON.stringify({ content, client_message_id: clientMessageId }),
  });
}
