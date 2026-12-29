import { useCallback, useEffect, useState } from 'react';
import { api, getErrorMessage } from '../api/client';
import type { BackendStatus, KBDoc, ScoreRecord } from '../types';

export function useWorkspaceData() {
  const [kbDocs, setKbDocs] = useState<KBDoc[]>([]);
  const [totalChunks, setTotalChunks] = useState(0);
  const [scores, setScores] = useState<ScoreRecord[]>([]);
  const [status, setStatus] = useState<BackendStatus>('checking');
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState('');

  const refreshDocs = useCallback(async () => {
    const data = await api.listDocs();
    setKbDocs(data.docs ?? []);
    setTotalChunks(data.total_chunks ?? 0);
  }, []);

  const refreshScores = useCallback(async () => {
    const data = await api.listScores();
    setScores(data.scores ?? []);
  }, []);

  const refresh = useCallback(async () => {
    const results = await Promise.allSettled([refreshDocs(), refreshScores(), api.health()]);
    setStatus(results.every((result) => result.status === 'fulfilled') ? 'online' : 'offline');
  }, [refreshDocs, refreshScores]);

  useEffect(() => {
    // 首次进入页面时加载后端数据
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(timer);
  }, [refresh]);

  useEffect(() => {
    if (status !== 'offline') return;
    const timer = window.setInterval(() => void refresh(), 8000);
    return () => window.clearInterval(timer);
  }, [status, refresh]);

  const clearScores = async () => {
    setClearing(true);
    setClearError('');
    try {
      await api.clearScores();
      setScores([]);
    } catch (error) {
      setClearError(getErrorMessage(error, '清空评分档案失败'));
    } finally {
      setClearing(false);
    }
  };

  return {
    kbDocs, totalChunks, scores, setScores, status,
    refresh, refreshDocs, refreshScores, clearScores, clearing, clearError,
  };
}
