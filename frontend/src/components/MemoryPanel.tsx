import { useState } from 'react';
import type { ScoreRecord } from '../types';
import Icon from './Icon';
import MarkdownText from './MarkdownText';

interface Props {
  scores: ScoreRecord[];
  clearing: boolean;
  error: string;
  busy: boolean;
  onClear: () => Promise<void>;
  onGoToInterview: () => void;
}

function scoreClass(score: number) {
  if (score >= 80) return 'good';
  if (score >= 60) return 'mid';
  return 'low';
}

export default function MemoryPanel({ scores, clearing, error, busy, onClear, onGoToInterview }: Props) {
  const [confirming, setConfirming] = useState(false);
  const average = scores.length
    ? Math.round(scores.reduce((sum, item) => sum + item.score, 0) / scores.length)
    : 0;
  const highest = scores.length ? Math.max(...scores.map((item) => item.score)) : 0;
  const needsWork = scores.filter((item) => item.score < 80).length;

  const topics = new Map<string, number[]>();
  for (const item of scores) {
    topics.set(item.topic, [...(topics.get(item.topic) ?? []), item.score]);
  }
  const topicAverages = [...topics.entries()]
    .map(([topic, values]) => ({
      topic,
      count: values.length,
      average: Math.round(values.reduce((sum, value) => sum + value, 0) / values.length),
    }))
    .sort((a, b) => a.average - b.average);

  const clear = async () => {
    await onClear();
    setConfirming(false);
  };

  return (
    <div className="stack">
      <div className="kpi-grid">
        <div className="card kpi"><span className="tile-icon indigo"><Icon name="interview" /></span><div><span>已评分题目</span><strong>{scores.length}<small> 题</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon green"><Icon name="chart" /></span><div><span>平均得分</span><strong>{scores.length ? average : '—'}<small> / 100</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon violet"><Icon name="sparkles" /></span><div><span>最高得分</span><strong>{scores.length ? highest : '—'}<small> / 100</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon amber"><Icon name="target" /></span><div><span>低于 80 分</span><strong>{needsWork}<small> 题</small></strong></div></div>
      </div>

      {error && <div className="alert" role="alert"><Icon name="alert" size={17} /><span>{error}</span></div>}

      {scores.length > 0 && (
        <section className="card">
          <div className="card-header"><div><h2>知识点掌握情况</h2><p>按平均分从低到高排列，优先复习薄弱知识点。</p></div></div>
          <div className="card-body topic-grid">
            {topicAverages.map((item) => (
              <div className="topic" key={item.topic}>
                <div className="topic-head">
                  <strong title={item.topic}>{item.topic}</strong>
                  <span className="muted">{item.count} 次</span>
                  <b>{item.average}</b>
                </div>
                <div className="progress" role="progressbar" aria-label={item.topic} aria-valuenow={item.average} aria-valuemin={0} aria-valuemax={100}>
                  <span className={scoreClass(item.average)} style={{ width: item.average + '%' }} />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="card">
        <div className="card-header">
          <div><h2>历史面试评分档案</h2><p>评分持久保存在本地文件中，重启后端不会丢失。</p></div>
          <button className="btn btn-danger btn-sm" disabled={!scores.length || clearing || busy} onClick={() => setConfirming(true)} title={busy ? '请等待当前面试回复结束后再清空' : undefined}>
            <Icon name="trash" size={14} />清空档案
          </button>
        </div>

        {confirming && (
          <div className="confirm-bar" role="alertdialog" aria-label="确认清空评分档案">
            <span>确定要删除全部 {scores.length} 条评分记录吗？此操作无法撤销。</span>
            <div>
              <button className="btn btn-secondary btn-sm" onClick={() => setConfirming(false)} disabled={clearing}>取消</button>
              <button className="btn btn-danger-solid btn-sm" onClick={clear} disabled={clearing || busy}>{clearing ? '正在清空…' : '确认清空'}</button>
            </div>
          </div>
        )}

        {scores.length === 0 ? (
          <div className="empty-state">
            <span className="empty-icon"><Icon name="chart" size={28} /></span>
            <h3>还没有评分记录</h3>
            <p>前往模拟面试，使用 Agent 模式回答一道题，即可开始积累你的评分档案。</p>
            <button className="btn btn-primary" onClick={onGoToInterview}>开始练习 <Icon name="arrow" size={16} /></button>
          </div>
        ) : (
          <div className="card-body stack-sm">
            {scores.map((item, index) => ({ item, index })).reverse().map(({ item, index }) => (
              <article className="score-record" key={index}>
                <div className="record-head">
                  <div><span className="record-index">#{String(index + 1).padStart(2, '0')}</span><h3>{item.topic}</h3></div>
                  <strong className={`record-score ${scoreClass(item.score)}`}>{item.score}<small> / 100</small></strong>
                </div>
                <div className="progress" role="progressbar" aria-label={item.topic + '得分'} aria-valuenow={item.score} aria-valuemin={0} aria-valuemax={100}>
                  <span className={scoreClass(item.score)} style={{ width: item.score + '%' }} />
                </div>
                <MarkdownText content={item.comment} />
                <time>{item.time}</time>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
