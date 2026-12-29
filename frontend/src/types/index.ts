export type Tab = 'analyze' | 'interview' | 'kb' | 'memory';
export type InterviewMode = 'agent' | 'stream';
export type BackendStatus = 'checking' | 'online' | 'offline';

export interface Profile {
  jd: string;
  resume: string;
}

export interface RewriteSuggestion {
  source_quote: string;
  original: string;
  improved: string;
  reason: string;
}

export interface MatchReport {
  score: number;
  summary: string;
  strengths: string[];
  gaps: string[];
  rewrite_suggestions: RewriteSuggestion[];
}

export interface RagSource {
  source: string;
  score: number;
  snippet: string;
}

export interface ToolTrace {
  tool: string;
  args: Record<string, unknown>;
  result: string;
}

export interface ScoreRecord {
  topic: string;
  score: number;
  comment: string;
  time: string;
}

export interface InterviewMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatMessage extends InterviewMessage {
  sources?: RagSource[];
  toolTraces?: ToolTrace[];
  memorySummary?: string;
  stopped?: boolean;
}

export interface KBDoc {
  doc_name: string;
  chunks: number;
  file_url?: string | null;
}

export interface KBListResponse {
  total_chunks: number;
  docs: KBDoc[];
}

export interface KBAddResponse {
  doc_name: string;
  chunks_added: number;
  total_chunks: number;
  file_url?: string | null;
}

export interface ScoresResponse {
  scores: ScoreRecord[];
}

export interface HealthResponse {
  status: string;
  kb_chunks: number;
  memory_scores: number;
}

export interface InterviewPayload extends Profile {
  messages: InterviewMessage[];
  use_rag: boolean;
}

export interface AgentResponse {
  reply: string;
  tool_traces: ToolTrace[];
  sources: RagSource[];
  scores: ScoreRecord[];
  memory_summary: string;
}

export interface StreamEvent {
  content?: string;
  sources?: RagSource[];
  memory_summary?: string;
  tool_trace?: ToolTrace;
  scores?: ScoreRecord[];
  error?: string;
}
