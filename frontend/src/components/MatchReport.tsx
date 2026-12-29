import { useState } from 'react';
import type { MatchReport as Report, RewriteSuggestion } from '../types';
import Icon from './Icon';
import ScoreRing from './ScoreRing';

function RewriteCard({ item, index }: { item: RewriteSuggestion; index: number }) {
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle');

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(item.improved);
      setCopyState('copied');
    } catch {
      setCopyState('failed');
    }
  };

  return (
    <article className="rewrite-card">
      <div className="rewrite-head">
        <span className="rewrite-index">建议 {String(index + 1).padStart(2, '0')}</span>
        <button type="button" className="btn btn-ghost btn-sm" onClick={copy}>
          <Icon name={copyState === 'copied' ? 'check' : 'copy'} size={14} />
          {copyState === 'copied' ? '已复制' : copyState === 'failed' ? '复制失败，请手动复制' : '复制改写'}
        </button>
      </div>
      <div className="source-quote"><span>原文依据</span><p>{item.source_quote}</p></div>
      <div className="diff-grid">
        <div className="diff before"><span className="diff-label">− 修改前</span><p>{item.original}</p></div>
        <div className="diff after"><span className="diff-label">+ 优化后</span><p>{item.improved}</p></div>
      </div>
      <p className="rewrite-reason"><Icon name="sparkles" size={15} /><span><strong>修改理由：</strong>{item.reason}</span></p>
    </article>
  );
}

export default function MatchReport({ report }: { report: Report }) {
  return (
    <div className="stack">
      <div className="report-summary">
        <ScoreRing score={report.score} />
        <div className="report-summary-text">
          <span className="eyebrow">MATCH OVERVIEW</span>
          <h3>岗位匹配度</h3>
          <p>{report.summary}</p>
          <div className="progress"><span style={{ width: report.score + '%' }} /></div>
        </div>
      </div>

      <div className="two-col">
        <FeedbackList title="匹配亮点" items={report.strengths} kind="strength" />
        <FeedbackList title="待提升项" items={report.gaps} kind="gap" />
      </div>

      <section>
        <div className="section-heading">
          <h3>简历改写建议</h3>
          <span className="badge">{report.rewrite_suggestions.length} 条</span>
        </div>
        <div className="stack-sm">
          {report.rewrite_suggestions.length > 0
            ? report.rewrite_suggestions.map((item, index) => <RewriteCard key={index} item={item} index={index} />)
            : <p className="muted">本次没有生成改写建议。</p>}
        </div>
      </section>
    </div>
  );
}

function FeedbackList({ title, items, kind }: { title: string; items: string[]; kind: 'strength' | 'gap' }) {
  return (
    <section className={`feedback ${kind}`}>
      <h3>
        <Icon name={kind === 'strength' ? 'check' : 'target'} size={18} />
        {title}
        <span className="feedback-count">{items.length}</span>
      </h3>
      {items.length ? (
        <ul>{items.map((item, index) => <li key={index}>{item}</li>)}</ul>
      ) : <p className="muted">暂无内容</p>}
    </section>
  );
}
