export type Decision = "acted" | "silent" | "hold" | "rejected" | "approved_executed" | "pending" | "unknown";
export interface Ev { doc: string; page: number; line?: number; quote: string; claim?: string }
export interface Step { i: number; t_ms: number; agent: string; type: string; name: string; summary: string; todos?: { content: string; status: string }[]; next_tools?: string[] }
export interface Change { label: string; old: unknown; new: unknown }
export interface Row { notice_id: string; title: string; deadline: string; target: string; d_day: number; conflicts: string[]; status: string; changes: Change[] }
export interface Deliverable { title: string; markdown: string; rows?: Row[] }
export interface StoreView { status: Record<string, string>; processed: number; schedule: Row[] }
export interface Rec {
  case_id: string; title: string;
  mode: { engine: string; label: string; llm_called: boolean; note?: string; framework: string; model: string };
  llm_usage?: { called: boolean; calls: number; models: string[]; prompt_tokens: number; completion_tokens: number; total_tokens: number; latency_ms?: number };
  langsmith: { enabled: boolean; note?: string; project?: string };
  run: { started_at: string; duration_ms: number };
  input: { event: Record<string, any>; attachment_head: string[] };
  deep_agents: { todos: { content: string; status: string }[]; subagents_used: string[]; steps: Step[] };
  docs_read: string[]; evidence: Ev[];
  tool_calls: { agent: string; name: string; args: any; result_preview?: string; error?: string; ms: number }[];
  state_writes: any[];
  outputs: Partial<Record<"checklist" | "schedule" | "reply_draft" | "action_plan", Deliverable>>;
  approval: null | { tool: string; args: any; allowed: string[]; status: string; decision: string; reason: string; decided_by: string };
  executed_external_actions: any[];
  final: { decision: Decision; reason: string; message: string };
  state_before: StoreView; state_after: StoreView;
}
export interface Index {
  mode: Rec["mode"]; profile: any; calendar: any; initial: StoreView; docs: string[];
  cases: { id: string; title: string; type: string; received_at: string; decision: Decision; reason: string }[];
}
export interface LogEntry { at: string; kind: string; case?: string; decision?: string; reason?: string; detail?: string }
