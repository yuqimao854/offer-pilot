import { useRef, useState } from 'react';
import { api, getErrorMessage } from '../api/client';
import type { KBDoc } from '../types';
import Icon from './Icon';

interface Props {
  docs: KBDoc[];
  totalChunks: number;
  onRefresh: () => Promise<void>;
}

export default function KnowledgeBasePanel({ docs, totalChunks, onRefresh }: Props) {
  const [docName, setDocName] = useState('');
  const [docContent, setDocContent] = useState('');
  const [saving, setSaving] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [query, setQuery] = useState('');
  const [notice, setNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const loadFile = async (file?: File) => {
    if (!file) return;
    if (!/\.(md|txt)$/i.test(file.name)) {
      setNotice({ type: 'error', text: '仅支持 .md 和 .txt 文件。' });
      return;
    }
    try {
      const content = await file.text();
      setDocName(file.name);
      setDocContent(content);
      setNotice(null);
    } catch {
      setNotice({ type: 'error', text: '读取文件失败，请重试或直接粘贴内容。' });
    }
  };

  const addDocument = async () => {
    if (saving) return;
    if (!docName.trim() || docContent.trim().length < 10) {
      setNotice({ type: 'error', text: '请填写文档名，且正文至少 10 个字。' });
      return;
    }
    setSaving(true);
    setNotice(null);
    try {
      const data = await api.addDoc({ doc_name: docName.trim(), content: docContent.trim() });
      setDocName('');
      setDocContent('');
      setNotice({
        type: 'success',
        text: `已入库「${data.doc_name}」，新增 ${data.chunks_added} 个片段（当前共 ${data.total_chunks} 块）。`,
      });
      try {
        await onRefresh();
      } catch {
        setNotice({ type: 'error', text: '文档已入库，但列表刷新失败，请点击刷新重试。' });
      }
    } catch (error) {
      setNotice({ type: 'error', text: '入库失败：' + getErrorMessage(error) });
    } finally {
      setSaving(false);
    }
  };

  const refresh = async () => {
    try {
      await onRefresh();
    } catch (error) {
      setNotice({ type: 'error', text: getErrorMessage(error, '刷新失败') });
    }
  };

  const filtered = docs.filter((doc) => doc.doc_name.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="stack">
      <div className="kpi-grid kpi-three">
        <div className="card kpi"><span className="tile-icon indigo"><Icon name="book" /></span><div><span>已索引文档</span><strong>{docs.length}<small> 篇</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon green"><Icon name="layers" /></span><div><span>知识片段</span><strong>{totalChunks}<small> 个</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon amber"><Icon name="search" /></span><div><span>检索方式</span><strong className="kpi-text">TF-IDF 关键词检索</strong></div></div>
      </div>

      <div className="kb-layout">
        <section className="card">
          <div className="card-header">
            <div><h2>已入库文档</h2><p>面试时会从这些资料中检索相关内容。</p></div>
            <button className="icon-button" onClick={refresh} aria-label="刷新文档列表" title="刷新文档列表"><Icon name="refresh" size={16} /></button>
          </div>
          <div className="card-body">
            <div className="search-box">
              <Icon name="search" size={16} />
              <input aria-label="搜索文档" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="按文档名称搜索…" />
            </div>
            {filtered.length ? (
              <ul className="doc-list">
                {filtered.map((doc) => (
                  <li key={doc.doc_name}>
                    <span className="tile-icon indigo"><Icon name="resume" size={18} /></span>
                    <div className="doc-info">
                      <strong title={doc.doc_name}>{doc.doc_name}</strong>
                      <span className="muted">{doc.doc_name === 'default-ai-interview-bank.md' ? '内置默认面经' : '自定义知识文档'}</span>
                    </div>
                    <span className="badge">{doc.chunks} 个片段</span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="empty-state compact"><Icon name="book" size={28} /><p>{query ? '没有找到匹配的文档' : '暂无文档，添加第一份面经吧。'}</p></div>
            )}
          </div>
          <div className="card-note"><Icon name="alert" size={15} />知识库保存在后端内存中，重启后恢复为默认面经。</div>
        </section>

        <section className="card">
          <div className="card-header">
            <div><h2>新增面经 / 技术笔记</h2><p>上传本地文件，或直接粘贴文字内容。</p></div>
          </div>
          <form onSubmit={(event) => { event.preventDefault(); void addDocument(); }}>
            <div className="card-body form-stack">
              <div
                className={`dropzone ${dragging ? 'dragging' : ''}`}
                onDragOver={(event) => { event.preventDefault(); if (!saving) setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  if (!saving) void loadFile(event.dataTransfer.files[0]);
                }}
              >
                <span className="upload-icon"><Icon name="upload" size={22} /></span>
                <div>
                  <strong>拖放文件到这里，或 <button type="button" className="text-button" disabled={saving} onClick={() => fileRef.current?.click()}>选择文件</button></strong>
                  <p>支持 .md、.txt 文本文件，导入后可预览和编辑</p>
                </div>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".md,.txt"
                  hidden
                  onChange={(event) => {
                    void loadFile(event.target.files?.[0]);
                    event.target.value = '';
                  }}
                />
              </div>

              <div className="editor-field">
                <div className="field-heading"><label htmlFor="kb-name">文档名称</label></div>
                <input id="kb-name" value={docName} disabled={saving} onChange={(event) => setDocName(event.target.value)} placeholder="例如：frontend-interview.md" />
              </div>
              <div className="editor-field">
                <div className="field-heading">
                  <label htmlFor="kb-content">文档正文</label>
                  <span className="muted">{docContent.length} 字</span>
                </div>
                <textarea id="kb-content" rows={9} value={docContent} disabled={saving} onChange={(event) => setDocContent(event.target.value)} placeholder="粘贴你的面经、项目复盘或技术笔记（至少 10 个字）…" />
              </div>
              {notice && (
                <div className={`notice ${notice.type}`} role="status">
                  <Icon name={notice.type === 'success' ? 'check' : 'alert'} size={16} />
                  <span>{notice.text}</span>
                </div>
              )}
            </div>
            <div className="card-footer">
              <span className="muted">每段最多 300 字，相邻片段重叠 50 字</span>
              <button className="btn btn-primary" type="submit" disabled={saving}>
                {saving ? <span className="spinner" /> : <Icon name="layers" size={16} />}
                {saving ? '切块入库中…' : '切块并入库'}
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
