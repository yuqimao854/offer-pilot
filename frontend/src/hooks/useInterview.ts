import { useEffect, useRef, useState } from 'react';
import type { Dispatch, SetStateAction } from 'react';
import { api, getErrorMessage, isAbortError } from '../api/client';
import type { ChatMessage, InterviewMode, Profile, RagSource, ScoreRecord } from '../types';

interface Options {
  profile: Profile;
  onError: (message: string) => void;
  setScores: Dispatch<SetStateAction<ScoreRecord[]>>;
  refreshScores: () => Promise<void>;
}

function mergeSources(previous: RagSource[], incoming: RagSource[]): RagSource[] {
  const seen = new Set(previous.map((item) => item.source));
  const merged = [...previous];
  for (const item of incoming) {
    if (!seen.has(item.source)) {
      seen.add(item.source);
      merged.push(item);
    }
  }
  return merged;
}

export function useInterview({ profile, onError, setScores, refreshScores }: Options) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [mode, setMode] = useState<InterviewMode>('agent');
  const [useRag, setUseRag] = useState(true);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => abortRef.current?.abort(), []);

  const updateLastMessage = (update: (message: ChatMessage) => ChatMessage) => {
    setMessages((previous) => {
      const last = previous[previous.length - 1];
      if (!last || last.role !== 'assistant') return previous;
      return [...previous.slice(0, -1), update(last)];
    });
  };

  const run = async (previous: ChatMessage[]) => {
    if (abortRef.current) return;
    const history = previous.filter((message) => message.content.trim());
    const controller = new AbortController();
    abortRef.current = controller;
    const activeMode = mode;

    setStreaming(true);
    onError('');
    setMessages([...history, { role: 'assistant', content: '' }]);

    const payload = {
      jd: profile.jd,
      resume: profile.resume,
      messages: history.map(({ role, content }) => ({ role, content })),
      use_rag: activeMode === 'agent' ? true : useRag,
    };

    try {
      if (activeMode === 'agent') {
        await api.streamAgent(payload, (event) => {
          if (controller.signal.aborted) return;

          // 评分落盘后立即更新档案，无需等待面试官回复结束
          if (Array.isArray(event.scores)) setScores(event.scores);

          updateLastMessage((message) => ({
            ...message,
            content: message.content + (event.content ?? ''),
            memorySummary: event.memory_summary ?? message.memorySummary,
            toolTraces: event.tool_trace
              ? [...(message.toolTraces ?? []), event.tool_trace]
              : message.toolTraces,
            sources: Array.isArray(event.sources)
              ? mergeSources(message.sources ?? [], event.sources)
              : message.sources,
          }));
        }, controller.signal);
      } else {
        await api.streamInterview(payload, (event) => {
          updateLastMessage((message) => ({
            ...message,
            content: message.content + (event.content ?? ''),
            sources: Array.isArray(event.sources) ? event.sources : message.sources,
          }));
        }, controller.signal);
      }
    } catch (error) {
      if (isAbortError(error) || controller.signal.aborted) {
        updateLastMessage((message) => ({ ...message, stopped: true }));
      } else {
        onError(getErrorMessage(error, '面试对话失败'));
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      // Agent 停止或失败前也可能已经保存评分
      if (activeMode === 'agent') void refreshScores().catch(() => undefined);
    }
  };

  const start = () => {
    setInput('');
    void run([]);
  };

  const send = () => {
    const text = input.trim();
    if (!text || abortRef.current || messages.length === 0) return;
    setInput('');
    void run([...messages, { role: 'user', content: text }]);
  };

  const stop = () => abortRef.current?.abort();

  return { messages, input, setInput, streaming, mode, setMode, useRag, setUseRag, start, send, stop };
}
