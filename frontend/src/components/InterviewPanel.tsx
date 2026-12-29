import { useEffect, useRef, useState } from 'react';
import type { useInterview } from '../hooks/useInterview';
import type { Profile, ScoreRecord } from '../types';
import ChatMessage from './ChatMessage';
import Icon from './Icon';
import ProfileEditor from './ProfileEditor';

interface Props {
  interview: ReturnType<typeof useInterview>;
  profile: Profile;
  onChangeProfile: (field: keyof Profile, value: string) => void;
  scores: ScoreRecord[];
  active: boolean;
  onOpenMemory: () => void;
}

export default function InterviewPanel({
  interview, profile, onChangeProfile, scores, active, onOpenMemory,
}: Props) {
  const { messages, input, setInput, streaming, mode, setMode, useRag, setUseRag } = interview;
  const chatRef = useRef<HTMLDivElement>(null);
  const autoScrollRef = useRef(true);
  const [showJump, setShowJump] = useState(false);

  useEffect(() => {
    const element = chatRef.current;
    if (active && element && autoScrollRef.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages, active, streaming]);

  const scrollToBottom = () => {
    const element = chatRef.current;
    if (!element) return;
    autoScrollRef.current = true;
    setShowJump(false);
    element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' });
  };

  const handleScroll = () => {
    const element = chatRef.current;
    if (!element || !active) return;
    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 60;
    autoScrollRef.current = nearBottom;
    setShowJump(!nearBottom);
  };

  const submit = (action: () => void) => {
    autoScrollRef.current = true;
    setShowJump(false);
    action();
  };

  const start = () => {
    if (messages.length > 0 && !window.confirm('重新开场将清空当前对话，历史评分档案会保留。确定继续吗？')) return;
    submit(interview.start);
  };

  const recent = scores.slice(-3).reverse();
  const average = scores.length
    ? Math.round(scores.reduce((sum, score) => sum + score.score, 0) / scores.length)
    : 0;

  return (
    <div className="interview-layout">
      <section className="card chat-card">
        <div className="chat-toolbar">
          <div className="segmented" role="group" aria-label="面试模式">
            <button type="button" title="自主调工具 + 自动打分 + 实时流式输出" aria-pressed={mode === 'agent'} className={mode === 'agent' ? 'active' : ''} disabled={streaming} onClick={() => setMode('agent')}>
              <Icon name="sparkles" size={15} />Agent 流式
            </button>
            <button type="button" title="仅 RAG 检索，不调工具" aria-pressed={mode === 'stream'} className={mode === 'stream' ? 'active' : ''} disabled={streaming} onClick={() => setMode('stream')}>
              <Icon name="stream" size={15} />轻量流式
            </button>
          </div>

          <div className="toolbar-actions">
            {mode === 'stream' && (
              <label className="switch-label">
                <input type="checkbox" checked={useRag} disabled={streaming} onChange={(event) => setUseRag(event.target.checked)} />
                <span>知识库检索</span>
              </label>
            )}
            {streaming ? (
              <button className="btn btn-danger btn-sm" onClick={interview.stop}>
                <Icon name="stop" size={13} />停止生成
              </button>
            ) : (
              <button className="btn btn-secondary btn-sm" onClick={start}>
                <Icon name={messages.length ? 'refresh' : 'play'} size={14} />
                {messages.length ? '重新开场' : '开始模拟面试'}
              </button>
            )}
          </div>
        </div>

        <p className="muted" style={{ margin: '8px 20px', fontSize: 13 }}>
          <strong>{mode === 'agent' ? 'Agent 流式' : '轻量流式'}：</strong>
          {mode === 'agent'
            ? '自主调工具 + 自动打分 + 实时流式输出'
            : '仅 RAG 检索，不调工具'}
        </p>

        <div className="chat-wrap">
          <div className="chat-viewport" ref={chatRef} onScroll={handleScroll} aria-live="polite" aria-relevant="additions text">
            {messages.length === 0 ? (
              <div className="chat-welcome">
                <div className="welcome-icon"><Icon name="interview" size={30} /></div>
                <span className="eyebrow">YOUR INTERVIEW STARTS HERE</span>
                <h2>准备好，开始一场模拟面试</h2>
                <p>面试官会结合你的简历和目标岗位逐题提问，<br />每一轮回答后给出点评，并继续深入追问。</p>
                <button className="btn btn-primary" onClick={start} disabled={streaming}>
                  <Icon name="play" size={16} />开始模拟面试
                </button>
                <div className="welcome-features">
                  <span><Icon name="book" size={15} />结合面经知识库</span>
                  <span><Icon name="target" size={15} />{mode === 'agent' ? '自动评分与点评' : '实时流式回复'}</span>
                  <span><Icon name="layers" size={15} />{mode === 'agent' ? '多轮对话记忆' : '可关闭知识检索'}</span>
                </div>
              </div>
            ) : (
              messages.map((message, index) => (
                <ChatMessage
                  key={index}
                  message={message}
                  pending={streaming && index === messages.length - 1}
                  mode={mode}
                />
              ))
            )}
          </div>
          {showJump && (
            <button className="jump-bottom" onClick={scrollToBottom}>
              <Icon name="down" size={14} />回到最新消息
            </button>
          )}
        </div>

        <form className="composer" onSubmit={(event) => { event.preventDefault(); submit(() => interview.send()); }}>
          <div className="composer-box">
            <textarea
              aria-label="你的回答"
              rows={2}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              disabled={streaming || messages.length === 0}
              placeholder={messages.length === 0 ? '点击「开始模拟面试」获取第一道题…' : '输入你的回答…'}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  // 中文输入法选词时，回车不应直接发送
                  if (event.nativeEvent.isComposing || event.keyCode === 229) return;
                  event.preventDefault();
                  if (input.trim() && !streaming) submit(interview.send);
                }
              }}
            />
            <div className="composer-bottom">
              <span className="muted"><kbd>Enter</kbd> 发送 <span className="separator">·</span> <kbd>Shift</kbd> + <kbd>Enter</kbd> 换行</span>
              <button type="submit" className="btn btn-primary btn-sm" disabled={streaming || messages.length === 0 || !input.trim()}>
                发送回答 <Icon name="send" size={14} />
              </button>
            </div>
          </div>
        </form>
      </section>

      <aside className="interview-aside">
        <section className="card context-card">
          <div className="aside-title">
            <span className="tile-icon indigo"><Icon name="briefcase" size={17} /></span>
            <div><h3>面试上下文</h3><p>与简历诊断共享同一份资料</p></div>
          </div>
          <div className="context-preview">
            <span className="mini-label">目标岗位</span>
            <strong>{profile.jd.split('\n')[0] || '尚未填写岗位 JD'}</strong>
            <span className="mini-label">个人背景</span>
            <p>{profile.resume || '尚未填写简历'}</p>
          </div>
          <details className="context-editor">
            <summary>编辑岗位与简历<Icon name="chevron" size={14} className="disclosure" /></summary>
            <ProfileEditor profile={profile} onChange={onChangeProfile} rows={6} stacked disabled={streaming} />
          </details>
          <div className="mode-note">
            <Icon name={mode === 'agent' ? 'sparkles' : 'stream'} size={16} />
            <p>{mode === 'agent'
              ? 'Agent 会自主检索面经、记录评分，并在对话较长时压缩早期内容。工具进度、评分和面试官回复都会实时显示。'
              : '每轮先检索面经知识库（可关闭），再逐字实时显示面试官回复，不调用工具，也不自动记录评分。'}</p>
          </div>
        </section>

        <section className="card recent-scores">
          <div className="section-heading">
            <h3>最近评分</h3>
            <button className="text-button" onClick={onOpenMemory}>查看全部 <Icon name="arrow" size={13} /></button>
          </div>
          {recent.length ? (
            <>
              <div className="recent-average"><strong>{average}</strong><span>平均分 / {scores.length} 条记录</span></div>
              <ul>
                {recent.map((score, index) => (
                  <li key={index}>
                    <span title={score.topic}>{score.topic}</span>
                    <strong className={score.score >= 80 ? 'score-good' : 'score-mid'}>{score.score}</strong>
                  </li>
                ))}
              </ul>
            </>
          ) : <p className="muted aside-empty">使用 Agent 流式模式回答问题后，这里会显示你的评分。</p>}
        </section>
      </aside>
    </div>
  );
}
