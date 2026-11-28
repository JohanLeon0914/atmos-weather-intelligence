import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert, Button, Card, Collapse, Empty, Flex, Input, Select, Space, Spin, Tag, Typography, message,
} from "antd";
import { PlusOutlined, SendOutlined, ToolOutlined } from "@ant-design/icons";
import {
  createConversation, fetchConversations, fetchMessages, sendMessage,
  type AgentMessage, type AgentToolTrace, type Conversation, type RunResponse,
} from "./api";

const { Text, Paragraph } = Typography;

function toolSummary(trace: AgentToolTrace): string {
  const result = trace.result.data;
  if (typeof result !== "object" || !result) return "Tool result recorded.";
  const value = result as Record<string, unknown>;
  if (typeof value.value === "string") return `${value.value} ${String(value.unit ?? "")}; ${String(value.observation_count ?? 0)} observations`;
  if (Array.isArray(value.cities)) {
    return value.cities.map((item) => {
      const city = item as Record<string, unknown>;
      return `${String((city.city as Record<string, unknown> | undefined)?.name ?? "City")}: ${String(city.value ?? "no data")} ${String(city.unit ?? "")}`;
    }).join(" · ");
  }
  if (Array.isArray(value.observations)) return `${String(value.observation_count ?? 0)} persisted observations`;
  if (value.status === "no_data") return "No matching persisted observations.";
  return String(value.message ?? "Tool execution completed.");
}

function ToolTrace({ trace }: { trace: AgentToolTrace }) {
  return (
    <Collapse
      size="small"
      className="agent-tool-trace"
      items={[{
        key: trace.id,
        label: <Space><ToolOutlined /><span>{trace.name}</span><Tag color={trace.status === "succeeded" ? "green" : "red"}>{trace.status}</Tag></Space>,
        children: <div className="agent-trace-content">
          <Text>{toolSummary(trace)}</Text>
          <Text type="secondary">Execution: {trace.duration_ms} ms</Text>
          <Text type="secondary">Validated filters</Text>
          <pre>{JSON.stringify(trace.arguments, null, 2)}</pre>
          <Text type="secondary">Sanitized evidence and result</Text>
          <pre>{JSON.stringify(trace.result, null, 2)}</pre>
        </div>,
      }]}
    />
  );
}

function MessageBubble({ item }: { item: AgentMessage }) {
  return (
    <article className={`agent-message agent-message-${item.role}`}>
      <div className="agent-message-meta"><Text strong>{item.role === "user" ? "You" : "ATMOS AI"}</Text><Text type="secondary">{new Date(item.created_at).toLocaleString()}</Text></div>
      <Paragraph className="agent-message-content">{item.content}</Paragraph>
      {item.run?.tools.map((trace) => <ToolTrace key={trace.id} trace={trace} />)}
      {item.run?.status === "failed" && <Tag color="red">Run failed · {item.run.error_code ?? "safe_error"}</Tag>}
      {item.run?.status === "completed" && item.run.tools.length > 0 && (
        <Text className="agent-run-time" type="secondary">{item.run.duration_ms ?? 0} ms · {item.run.iterations} model step(s)</Text>
      )}
    </article>
  );
}

export function AgentAssistant() {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState("");
  const [draft, setDraft] = useState("");
  const [sendError, setSendError] = useState("");
  const transcriptRef = useRef<HTMLDivElement>(null);
  const [toast, contextHolder] = message.useMessage();
  const conversations = useQuery({
    queryKey: ["agent-conversations"],
    queryFn: ({ signal }) => fetchConversations(signal),
    staleTime: 5_000,
    retry: 0,
  });
  const rows = useMemo(() => conversations.data?.results ?? [], [conversations.data?.results]);
  const activeConversationId = selectedId || rows[0]?.id || "";
  const messages = useQuery({
    queryKey: ["agent-messages", activeConversationId],
    queryFn: ({ signal }) => fetchMessages(activeConversationId, signal),
    enabled: Boolean(activeConversationId),
    staleTime: 0,
    retry: 0,
  });
  const history = messages.data?.results;
  const latestMessageId = history?.[history.length - 1]?.id;
  useLayoutEffect(() => {
    const transcript = transcriptRef.current;
    if (latestMessageId && transcript) transcript.scrollTop = transcript.scrollHeight;
  }, [latestMessageId]);
  const csrfToken = conversations.data?.csrf_token ?? "";
  const createMutation = useMutation({
    mutationFn: () => createConversation(csrfToken),
    onSuccess: async (conversation) => {
      setSelectedId(conversation.id);
      await queryClient.invalidateQueries({ queryKey: ["agent-conversations"] });
    },
    onError: (error) => toast.error(error.message),
  });
  const sendMutation = useMutation({
    mutationFn: async ({ content, conversationId }: { content: string; conversationId: string }): Promise<{ result: RunResponse; conversation: Conversation }> => {
    let conversation = rows.find((item) => item.id === conversationId);
      if (!conversation) conversation = await createConversation(csrfToken);
      const result = await sendMessage(conversation.id, content, csrfToken, crypto.randomUUID());
      return { result, conversation };
    },
    onSuccess: async ({ result, conversation }) => {
      setSelectedId(conversation.id);
      setDraft("");
      setSendError("");
      if (result.run.status === "failed") setSendError(result.assistant_message?.content ?? "The assistant run failed.");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["agent-conversations"] }),
        queryClient.invalidateQueries({ queryKey: ["agent-messages", conversation.id] }),
      ]);
    },
    onError: (error) => setSendError(error.message),
  });
  const conversationOptions = useMemo(() => rows.map((item) => ({ value: item.id, label: item.title })), [rows]);
  const submit = () => {
    const content = draft.trim();
    if (!content || sendMutation.isPending || !csrfToken) return;
    setSendError("");
    sendMutation.mutate({ content, conversationId: activeConversationId });
  };

  return (
    <Card className="agent-card" title={<div><span className="section-label">ATMOS AI</span><Typography.Title level={3}>Ask about persisted weather</Typography.Title></div>}>
      {contextHolder}
      {conversations.isError && <Alert type="error" showIcon title="Assistant service unavailable" description="Conversation history could not be loaded." action={<Button size="small" onClick={() => void conversations.refetch()}>Retry</Button>} />}
      {!conversations.isPending && conversations.data?.agent.status === "unavailable" && (
        <Alert className="agent-unavailable" type="warning" showIcon title="AI provider is not configured" description="Weather history remains available. Configure an authorized LLM model and credential to enable ATMOS AI. No scripted model is substituted." />
      )}
      <Flex className="agent-toolbar" wrap gap={10}>
        <Select
          aria-label="Conversation"
          value={activeConversationId || undefined}
          options={conversationOptions}
          loading={conversations.isPending}
          onChange={setSelectedId}
          placeholder="Select a conversation"
          notFoundContent="No conversations yet"
        />
        <Button icon={<PlusOutlined />} disabled={!csrfToken || createMutation.isPending} loading={createMutation.isPending} onClick={() => createMutation.mutate()}>New conversation</Button>
        {conversations.data?.agent.status === "available" && conversations.data.agent.model && <Tag>{conversations.data.agent.model}</Tag>}
      </Flex>
      <div ref={transcriptRef} className="agent-transcript" aria-live="polite" aria-busy={messages.isFetching || sendMutation.isPending}>
        {messages.isPending && activeConversationId ? <div className="agent-loading"><Spin /> Loading conversation…</div> : null}
        {messages.isError && <Alert type="error" showIcon title="Conversation could not be loaded" action={<Button size="small" onClick={() => void messages.refetch()}>Retry</Button>} />}
        {!messages.isPending && !messages.isError && (messages.data?.results.length ?? 0) === 0 && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Ask a question about saved weather observations" />}
        {history?.map((item) => <MessageBubble key={item.id} item={item} />)}
        {sendMutation.isPending && <div className="agent-loading"><Spin size="small" /> Running bounded weather tools…</div>}
      </div>
      {sendError && <Alert className="agent-send-error" type="error" showIcon title={sendError} action={<Button size="small" onClick={submit}>Retry</Button>} />}
      <form className="agent-composer" onSubmit={(event) => { event.preventDefault(); submit(); }}>
        <Input.TextArea
          aria-label="Ask ATMOS AI"
          value={draft}
          onChange={(event) => setDraft(event.target.value.slice(0, 4000))}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            if (!event.repeat) submit();
          }}
          maxLength={4000}
          rows={2}
          placeholder="Ask in English or Spanish about stored observations…"
        />
        <Button htmlType="submit" type="primary" icon={<SendOutlined />} loading={sendMutation.isPending} disabled={!draft.trim() || sendMutation.isPending || !csrfToken}>Send</Button>
      </form>
      <Text className="agent-footnote" type="secondary">Answers use persisted observations only. Synthetic demo evidence is explicitly labeled.</Text>
    </Card>
  );
}
