import type { BackendStatus, Tab } from '../types';
import Icon from './Icon';
import type { IconName } from './Icon';

const NAV_ITEMS: { id: Tab; label: string; icon: IconName }[] = [
  { id: 'analyze', label: '简历诊断', icon: 'resume' },
  { id: 'interview', label: '模拟面试', icon: 'interview' },
  { id: 'kb', label: '面经知识库', icon: 'book' },
  { id: 'memory', label: '评分档案', icon: 'chart' },
];

interface Props {
  tab: Tab;
  onChange: (tab: Tab) => void;
  totalChunks: number;
  scoreCount: number;
  status: BackendStatus;
}

const STATUS_LABEL: Record<BackendStatus, string> = {
  checking: '连接中',
  online: '服务已连接',
  offline: '服务未连接',
};

export default function Header({ tab, onChange, totalChunks, scoreCount, status }: Props) {
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); onChange('interview'); }}>
          <span className="brand-mark"><Icon name="logo" size={21} /></span>
          <span>
            <strong>OfferPilot</strong>
            <small>AI 求职工作台</small>
          </span>
        </a>

        <nav className="main-nav" aria-label="主导航">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${tab === item.id ? 'active' : ''}`}
              aria-current={tab === item.id ? 'page' : undefined}
              onClick={() => onChange(item.id)}
            >
              <Icon name={item.icon} size={17} />
              <span>{item.label}</span>
              {item.id === 'kb' && <span className="nav-count" title="知识库片段数">{totalChunks}</span>}
              {item.id === 'memory' && <span className="nav-count" title="历史评分记录数">{scoreCount}</span>}
            </button>
          ))}
        </nav>

        <div className={`connection ${status}`} role="status">
          <span className="status-dot" />
          {STATUS_LABEL[status]}
        </div>
      </div>
    </header>
  );
}
