import { useRef, useState } from 'react';
import { addKbDoc, getErrorMessage, uploadKbFile } from '../api/client';
import type { KBDoc } from '../types';
import Icon from './Icon';

interface Props {
  docs: KBDoc[];
  totalChunks: number;
  onRefresh: () => Promise<void>;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
}

export default function KnowledgeBasePanel({ docs, totalChunks, onRefresh }: Props) {
  const [docName, setDocName] = useState('');
  const [docContent, setDocContent] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [query, setQuery] = useState('');
  const [notice, setNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const autoNameRef = useRef<string | null>(null);
  const busyRef = useRef(false);

  const selectFiles = (files: File[]) => {
    if (!files.length || busyRef.current) return;
    if (files.length > 1) {
      setNotice({ type: 'error', text: '一次只能添加一个文件，请选择单个文件。' });
      return;
    }
    const file = files[0];
    if (!/\.(pdf|md|txt)$/i.test(file.name)) {
      setNotice({ type: 'error', text: '格式不支持，仅支持 .pdf、.md 和 .txt 文件。' });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setNotice({ type: 'error', text: '文件不能超过 10 MB。' });
      return;
    }
    if (!docName.trim() || (autoNameRef.current !== null && docName === autoNameRef.current)) {
      setDocName(file.name);
      autoNameRef.current = file.name;
    }
    setSelectedFile(file);
    setNotice(null);
  };

  const clearFile = () => {
    setSelectedFile(null);
    if (fileRef.current) fileRef.current.value = '';
    if (autoNameRef.current !== null && docName === autoNameRef.current) {
      setDocName('');
    }
    autoNameRef.current = null;
    setNotice(null);
  };

  const canSubmit = !saving && (
    selectedFile !== null || (Boolean(docName.trim()) && docContent.trim().length >= 10)
  );

  const addDocument = async () => {
    if (saving || busyRef.current) return;
    if (!selectedFile && (!docName.trim() || docContent.trim().length < 10)) {
      setNotice({ type: 'error', text: '请选择文件，或填写文档名并输入至少 10 个字的正文。' });
      return;
    }
    busyRef.current = true;
    setSaving(true);
    setNotice(null);
    try {
      const isFile = selectedFile !== null;
      const data = selectedFile
        ? await uploadKbFile(selectedFile, docName.trim() || undefined)
        : await addKbDoc(docName.trim(), docContent.trim());
      setSelectedFile(null);
      setDocName('');
      setDocContent('');
      autoNameRef.current = null;
      if (fileRef.current) fileRef.current.value = '';

      let result = '已切块入库';
      if (data.file_url) {
        result = isFile
          ? '已存入云端 OSS 并切块入库'
          : '已保存为 ' + (data.file_url.toLowerCase().endsWith('.md') ? '.md' : '.txt') + ' 文件并存入云端 OSS，文本已切块入库';
      } else if (isFile) {
        result = '已切块入库（未配置云端 OSS，原文件未保存）';
      }
      setNotice({
        type: 'success',
        text: '「' + data.doc_name + '」' + result + '，新增 ' + data.chunks_added + ' 个片段（当前共 ' + data.total_chunks + ' 块）。',
      });
      try {
        await onRefresh();
      } catch {
        setNotice({ type: 'error', text: '文档已入库，但列表刷新失败，请点击刷新重试。' });
      }
    } catch (error) {
      setNotice({ type: 'error', text: '入库失败：' + getErrorMessage(error, '入库失败，请重试') });
    } finally {
      busyRef.current = false;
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

  const noticeElement = notice && (
    <div className={'notice ' + notice.type} role="status">
      <Icon name={notice.type === 'success' ? 'check' : 'alert'} size={16} />
      <span>{notice.text}</span>
    </div>
  );

  return (
    <div className="stack">
      <div className="kpi-grid kpi-three">
        <div className="card kpi"><span className="tile-icon indigo"><Icon name="book" /></span><div><span>已索引文档</span><strong>{docs.length}<small> 篇</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon green"><Icon name="layers" /></span><div><span>知识片段</span><strong>{totalChunks}<small> 个</small></strong></div></div>
        <div className="card kpi"><span className="tile-icon amber"><Icon name="search" /></span><div><span>检索方式</span><strong className="kpi-text">TF-IDF + 向量混合检索</strong></div></div>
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
                  <li key={doc.file_url ? 'file:' + doc.file_url : 'text:' + doc.doc_name}>
                    <span className="tile-icon indigo"><Icon name="resume" size={18} /></span>
                    <div className="doc-info">
                      <strong title={doc.doc_name}>{doc.doc_name}</strong>
                      <span className="muted">{doc.doc_name === 'default-ai-interview-bank.md' ? '内置默认面经' : '自定义知识文档'}</span>
                      {doc.file_url && (
                        <a className="doc-original-link" href={doc.file_url} target="_blank" rel="noopener noreferrer">查看原文件</a>
                      )}
                    </div>
                    <span className="badge">{doc.chunks} 个片段</span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="empty-state compact"><Icon name="book" size={28} /><p>{query ? '没有找到匹配的文档' : '还没有文档，添加第一份面经吧。'}</p></div>
            )}
          </div>
          <div className="card-note"><Icon name="alert" size={15} />已入库的知识片段用于面试检索；保存了原文件的文档可通过「查看原文件」打开。</div>
        </section>

        <section className="card">
          <div className="card-header">
            <div><h2>新增面经 / 技术笔记</h2><p>上传本地文件，或直接粘贴文字内容。</p></div>
          </div>
          <form onSubmit={(event) => { event.preventDefault(); void addDocument(); }}>
            <div className="card-body form-stack">
              <div
                className={'dropzone' + (dragging ? ' dragging' : '') + (selectedFile ? ' has-file' : '')}
                onDragOver={(event) => { event.preventDefault(); if (!saving) setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  if (!saving) selectFiles(Array.from(event.dataTransfer.files));
                }}
              >
                {saving ? <span className="spinner" /> : <span className="upload-icon"><Icon name={selectedFile ? 'resume' : 'upload'} size={22} /></span>}
                <div className="dropzone-content">
                  {selectedFile ? (
                    <div className="selected-file">
                      <div className="selected-file-info">
                        <strong title={selectedFile.name}>{selectedFile.name}</strong>
                        <p>{formatFileSize(selectedFile.size)} · 待提交</p>
                      </div>
                      <div className="selected-file-actions">
                        <button type="button" className="text-button" disabled={saving} onClick={() => fileRef.current?.click()}>更换文件</button>
                        <button type="button" className="btn btn-secondary btn-sm" disabled={saving} onClick={clearFile} aria-label="移除已选文件">移除 ×</button>
                      </div>
                    </div>
                  ) : (
                    <strong>拖放文件到这里，或 <button type="button" className="text-button" disabled={saving} onClick={() => fileRef.current?.click()}>选择文件</button></strong>
                  )}
                  <p>支持 .pdf、.md、.txt，单个文件不超过 10 MB，选好后点击下方「切块并入库」提交</p>
                </div>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".pdf,.md,.txt"
                  hidden
                  disabled={saving}
                  onChange={(event) => {
                    selectFiles(Array.from(event.target.files ?? []));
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
                  <span className="muted">{selectedFile ? '已选择本地文件' : docContent.length + ' 字'}</span>
                </div>
                <textarea
                  id="kb-content"
                  rows={9}
                  value={selectedFile ? '' : docContent}
                  disabled={saving || selectedFile !== null}
                  onChange={(event) => setDocContent(event.target.value)}
                  placeholder={selectedFile ? '已选择本地文件，点击「切块并入库」后将自动解析文件内容。如需手动粘贴文字，请先移除文件。' : '粘贴你的面经、项目复盘或技术笔记（至少 10 个字）…'}
                />
                {selectedFile && docContent && <p className="muted preserved-text">你之前输入的文字已暂时保留，移除文件后可继续编辑。</p>}
              </div>
              {noticeElement}
            </div>
            <div className="card-footer">
              <span className="muted">每段最多 300 字，相邻片段重叠 50 字</span>
              <button className="btn btn-primary" type="submit" disabled={!canSubmit}>
                {saving ? <span className="spinner" /> : <Icon name="layers" size={16} />}
                {saving ? (selectedFile ? '文件上传中…' : '切块入库中…') : '切块并入库'}
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
