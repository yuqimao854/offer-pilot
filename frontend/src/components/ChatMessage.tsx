import type { ChatMessage as Message, InterviewMode } from '../types';
import Icon from './Icon';
import MarkdownText from './MarkdownText';

interface Props {
  message: Message;
  pending: boolean;
  mode: InterviewMode;
}

export default function ChatMessage({ message, pending, mode }: Props) {
  const isUser = message.role === 'user';

  return (
    <article className={`message-row ${isUser ? 'from-user' : 'from-assistant'}`}>
      <div className="avatar" aria-hidden="true">
        <Icon name={isUser ? 'user' : 'sparkles'} size={17} />
      </div>
      <div className="message-content">
        <div className="message-author">{isUser ? '你' : 'OfferPilot 面试官'}</div>

        {message.memorySummary && (
          <div className="memory-banner">
            <Icon name="layers" size={16} />
            <div><strong>短期记忆已压缩</strong><p>{message.memorySummary}</p></div>
          </div>
        )}

        <div className="bubble">
          {message.content ? (
            isUser ? <p className="plain-text">{message.content}</p> : <MarkdownText content={message.content} />
          ) : pending ? (
            <div className="thinking">
              <span className="typing"><i /><i /><i /></span>
              {mode === 'agent' ? 'Agent 正在思考并调用工具…' : '面试官正在思考…'}
            </div>
          ) : (
            <span className="muted">{message.stopped ? '已停止生成' : '本轮未收到回复，你可以继续发送消息或重新开场。'}</span>
          )}
          {pending && message.content && <span className="stream-cursor" />}
          {message.stopped && message.content && <div className="stopped-note">已停止生成</div>}
        </div>

        {!isUser && !!message.toolTraces?.length && (
          <div className="attachments">
            <div className="attachment-title"><Icon name="tool" size={14} />Agent 工具调用轨迹</div>
            {message.toolTraces.map((trace, index) => (
              <details className="tool-trace" key={index}>
                <summary>
                  <code>{trace.tool}</code>
                  <span className="tool-result">{trace.result}</span>
                  <Icon name="chevron" size={14} className="disclosure" />
                </summary>
                <pre>{JSON.stringify(trace.args, null, 2)}</pre>
              </details>
            ))}
          </div>
        )}

        {!isUser && !!message.sources?.length && (
          <div className="attachments">
            <div className="attachment-title"><Icon name="book" size={14} />参考面经来源 · {message.sources.length}</div>
            <div className="citations">
              {message.sources.map((source, index) => (
                <div className="citation" key={index}>
                  <div className="citation-head">
                    <strong title={source.source}>{source.source}</strong>
                    <span>相关度 {source.score}</span>
                  </div>
                  <p>{source.snippet}</p>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
