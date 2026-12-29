import { useEffect, useRef, useState } from 'react';
import { api, getErrorMessage } from '../api/client';
import { SAMPLE_JD, SAMPLE_RESUME } from '../constants/samples';
import type { MatchReport as Report, Profile } from '../types';
import Icon from './Icon';
import MatchReport from './MatchReport';
import ProfileEditor from './ProfileEditor';

interface Props {
  profile: Profile;
  onChange: (field: keyof Profile, value: string) => void;
  onGoToInterview: () => void;
}

export default function AnalyzePanel({ profile, onChange, onGoToInterview }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [report, setReport] = useState<Report | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const reportRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!loading) return;
    const timer = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [loading]);

  useEffect(() => {
    if (report) reportRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [report]);

  const valid = profile.jd.trim().length >= 10 && profile.resume.trim().length >= 10;

  const analyze = async () => {
    if (loading || !valid) return;
    setLoading(true);
    setElapsed(0);
    setError('');
    setReport(null);
    try {
      setReport(await api.analyze(profile));
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const restoreSamples = () => {
    onChange('jd', SAMPLE_JD);
    onChange('resume', SAMPLE_RESUME);
  };

  return (
    <div className="stack">
      <section className="card">
        <div className="card-header">
          <div>
            <h2>准备你的求职资料</h2>
            <p>AI 将对照岗位要求分析简历，改写建议只基于你的真实经历。</p>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={restoreSamples} disabled={loading}>
            <Icon name="refresh" size={14} />恢复示例
          </button>
        </div>
        <div className="card-body">
          <ProfileEditor profile={profile} onChange={onChange} disabled={loading} />
          {!valid && <p className="hint warning-text">岗位 JD 和简历都需要至少填写 10 个字。</p>}
        </div>
        <div className="card-footer">
          <span className="muted footer-note"><Icon name="check" size={15} />JD 与简历会同步用于模拟面试</span>
          <button className="btn btn-primary" onClick={analyze} disabled={loading || !valid}>
            {loading ? <span className="spinner" /> : <Icon name="sparkles" size={16} />}
            {loading ? 'AI 诊断中…' : '开始 AI 诊断'}
          </button>
        </div>
      </section>

      {error && <div className="alert" role="alert"><Icon name="alert" size={17} /><span>{error}</span></div>}

      {loading && (
        <section className="card empty-state" aria-live="polite">
          <span className="empty-icon"><span className="spinner spinner-lg" /></span>
          <h3>正在生成诊断报告</h3>
          <p>已等待 {elapsed} 秒。模型需要一些时间分析匹配度并生成改写建议，切换页面不会中断诊断。</p>
          <div className="skeleton-group"><div className="skeleton" /><div className="skeleton short" /></div>
        </section>
      )}

      {!loading && !report && !error && (
        <section className="analysis-preview" aria-label="诊断内容">
          <div><span className="tile-icon indigo"><Icon name="target" /></span><div><h3>匹配度评估</h3><p>量化简历与目标岗位的契合程度</p></div></div>
          <div><span className="tile-icon amber"><Icon name="chart" /></span><div><h3>优势与短板</h3><p>识别核心竞争力与待提升技能</p></div></div>
          <div><span className="tile-icon green"><Icon name="resume" /></span><div><h3>有据可依的改写</h3><p>逐条对照原文，给出优化表达</p></div></div>
        </section>
      )}

      {report && (
        <div ref={reportRef} className="scroll-anchor">
          <div className="report-title">
            <h2>诊断报告</h2>
            <button className="btn btn-secondary btn-sm" onClick={onGoToInterview}>
              前往模拟面试 <Icon name="arrow" size={15} />
            </button>
          </div>
          <MatchReport report={report} />
        </div>
      )}
    </div>
  );
}
