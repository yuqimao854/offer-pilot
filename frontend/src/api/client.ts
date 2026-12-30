import type {
  AgentResponse, HealthResponse, InterviewPayload, KBAddResponse,
  KBListResponse, MatchReport, Profile, ScoresResponse, StreamEvent,
} from '../types';

// 生产构建默认使用同域接口；本地开发默认连接本地 FastAPI
export const API_BASE = (
  import.meta.env.VITE_API_BASE ||
  (import.meta.env.PROD ? '' : 'http://127.0.0.1:8000')
).replace(/\/+$/, '');

export function isAbortError(error: unknown): boolean {
  return typeof error === 'object' && error !== null &&
    'name' in error && error.name === 'AbortError';
}

export function getErrorMessage(error: unknown, fallback = '请求失败，请稍后重试'): string {
  if (error instanceof TypeError) {
    return '无法连接后端服务，请确认 FastAPI 已启动，并检查网络连接。';
  }
  return error instanceof Error ? error.message : fallback;
}

async function readError(response: Response): Promise<Error> {
  const text = await response.text();
  let detail = text;
  try {
    const data = JSON.parse(text);
    if (typeof data.detail === 'string') {
      detail = data.detail;
    } else if (Array.isArray(data.detail)) {
      detail = data.detail
        .map((item: { loc?: string[]; msg?: string }) =>
          [item.loc?.slice(1).join('.'), item.msg].filter(Boolean).join(': '))
        .join('；');
    }
  } catch {
    // 非 JSON 错误响应保留原文
  }
  return new Error(detail || `请求失败：HTTP ${response.status}`);
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) throw await readError(response);
  return response;
}

function post(body: unknown, signal?: AbortSignal): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await send(path, init);
  return response.json() as Promise<T>;
}

function parseEvent(frame: string): StreamEvent | 'done' | null {
  const data = frame
    .split(/\r?\n/)
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n');
  if (!data) return null;
  if (data.trim() === '[DONE]') return 'done';

  let event: StreamEvent;
  try {
    event = JSON.parse(data) as StreamEvent;
  } catch {
    return null;
  }
  if (event.error) throw new Error(event.error);
  return event;
}

async function readInterviewStream(
  path: string,
  payload: InterviewPayload,
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await send(path, post(payload, signal));
  if (!response.body) throw new Error('浏览器未返回可读取的流式响应');

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let finished = false;

  const consume = (frame: string) => {
    const event = parseEvent(frame);
    if (event === 'done') finished = true;
    else if (event) onEvent(event);
  };

  try {
    while (!finished) {
      const { done, value } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });

      // 保留最后一段不完整的 SSE 帧，等待下一次数据到达
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? '';
      for (const frame of frames) {
        consume(frame);
        if (finished) break;
      }
      if (done) {
        if (!finished && buffer.trim()) consume(buffer);
        break;
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export const api = {
  health: (signal?: AbortSignal) =>
    request<HealthResponse>('/health', { signal }),
  analyze: (profile: Profile) =>
    request<MatchReport>('/api/analyze', post(profile)),
  listDocs: (signal?: AbortSignal) =>
    request<KBListResponse>('/api/kb/docs', { signal }),
  addDoc: (doc: { doc_name: string; content: string }) =>
    request<KBAddResponse>('/api/kb/docs', post(doc)),
  uploadDoc: (file: File, docName?: string) => {
    const formData = new FormData();
    formData.append('file', file);
    if (docName?.trim()) formData.append('doc_name', docName.trim());
    // 不手动设置 Content-Type，让浏览器自动添加 multipart 边界
    return request<KBAddResponse>('/api/kb/upload', { method: 'POST', body: formData });
  },
  listScores: (signal?: AbortSignal) =>
    request<ScoresResponse>('/api/memory/scores', { signal }),
  clearScores: () =>
    request<{ status: string }>('/api/memory/scores', { method: 'DELETE' }),
  runAgent: (payload: InterviewPayload, signal?: AbortSignal) =>
    request<AgentResponse>('/api/interview/agent', post(payload, signal)),
  streamInterview: (
    payload: InterviewPayload,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
  ) => readInterviewStream('/api/interview/stream', payload, onEvent, signal),
  streamAgent: (
    payload: InterviewPayload,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal,
  ) => readInterviewStream('/api/interview/agent/stream', payload, onEvent, signal),
};

export function uploadKbFile(file: File, docName?: string): Promise<KBAddResponse> {
  return api.uploadDoc(file, docName);
}

export function addKbDoc(docName: string, content: string): Promise<KBAddResponse> {
  return api.addDoc({ doc_name: docName, content });
}
