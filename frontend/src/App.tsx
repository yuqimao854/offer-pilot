import { useState } from 'react';
import AnalyzePanel from './components/AnalyzePanel';
import Header from './components/Header';
import Icon from './components/Icon';
import InterviewPanel from './components/InterviewPanel';
import KnowledgeBasePanel from './components/KnowledgeBasePanel';
import MemoryPanel from './components/MemoryPanel';
import { SAMPLE_JD, SAMPLE_RESUME } from './constants/samples';
import { useInterview } from './hooks/useInterview';
import { useWorkspaceData } from './hooks/useWorkspaceData';
import type { Profile, Tab } from './types';

const PAGES: Record<Tab, { title: string; description: string }> = {
  analyze: { title: '简历诊断', description: '对照目标岗位，发现你的优势，让每一段经历都表达得更准确。' },
  interview: { title: '模拟面试间', description: '在真实感的对话中练习表达，获得即时反馈，逐步攻克薄弱知识点。' },
  kb: { title: '面经知识库', description: '整理面经与技术笔记，让 AI 面试官基于你的资料提问和点评。' },
  memory: { title: '面试评分档案', description: '回顾每次回答的评分与反馈，持续追踪你的面试表现。' },
};

export default function App() {
  const [tab, setTab] = useState<Tab>('interview');
  const [profile, setProfile] = useState<Profile>({ jd: SAMPLE_JD, resume: SAMPLE_RESUME });
  const [error, setError] = useState('');
  const workspace = useWorkspaceData();
  const interview = useInterview({
    profile,
    onError: setError,
    setScores: workspace.setScores,
    refreshScores: workspace.refreshScores,
  });

  const updateProfile = (field: keyof Profile, value: string) => {
    setProfile((previous) => ({ ...previous, [field]: value }));
  };

  const changeTab = (next: Tab) => {
    setTab(next);
    window.scrollTo({ top: 0 });
  };

  const panelProps = (id: Tab) => ({ hidden: tab !== id, className: 'page-panel' });

  return (
    <div className="app-shell">
      <Header
        tab={tab}
        onChange={changeTab}
        totalChunks={workspace.totalChunks}
        scoreCount={workspace.scores.length}
        status={workspace.status}
      />

      <main className="main-content">
        <div className="page-heading">
          <div>
            <div className="breadcrumb">工作台 <span>/</span> {PAGES[tab].title}</div>
            <h1>{PAGES[tab].title}</h1>
            <p>{PAGES[tab].description}</p>
          </div>
          <div className="heading-badge"><Icon name="sparkles" size={15} />AI 简历诊断与模拟面试</div>
        </div>

        {workspace.status === 'offline' && (
          <div className="alert warning" role="status">
            <Icon name="alert" size={17} />
            <span>暂时无法连接后端服务，请确认服务已启动。页面会自动重试。</span>
            <button className="text-button" onClick={() => void workspace.refresh()}>立即重试</button>
          </div>
        )}

        {error && (
          <div className="alert" role="alert">
            <Icon name="alert" size={17} />
            <span>{error}</span>
            <button className="icon-button" onClick={() => setError('')} aria-label="关闭错误提示"><Icon name="x" size={16} /></button>
          </div>
        )}

        {/* 保留各面板的挂载状态，切换页面时不会丢失对话或表单内容 */}
        <div {...panelProps('analyze')}>
          <AnalyzePanel profile={profile} onChange={updateProfile} onGoToInterview={() => changeTab('interview')} />
        </div>
        <div {...panelProps('interview')}>
          <InterviewPanel
            interview={interview}
            profile={profile}
            onChangeProfile={updateProfile}
            scores={workspace.scores}
            active={tab === 'interview'}
            onOpenMemory={() => changeTab('memory')}
          />
        </div>
        <div {...panelProps('kb')}>
          <KnowledgeBasePanel docs={workspace.kbDocs} totalChunks={workspace.totalChunks} onRefresh={workspace.refreshDocs} />
        </div>
        <div {...panelProps('memory')}>
          <MemoryPanel
            scores={workspace.scores}
            clearing={workspace.clearing}
            error={workspace.clearError}
            busy={interview.streaming}
            onClear={workspace.clearScores}
            onGoToInterview={() => changeTab('interview')}
          />
        </div>
      </main>
    </div>
  );
}
