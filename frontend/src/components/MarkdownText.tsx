import { Fragment } from 'react';
import type { ReactNode } from 'react';

const INLINE_TOKEN = /(`[^`\n]+`|\*\*[^*\n]+\*\*)/g;
const BULLET = /^\s*[-*+]\s+(.+)$/;
const ORDERED = /^\s*(\d+)[.)、]\s+(.+)$/;
const HEADING = /^\s*#{1,6}\s+(.+)$/;
const FENCE = /^\s*```/;

type Block =
  | { kind: 'paragraph' | 'heading' | 'code'; lines: string[] }
  | { kind: 'ul' | 'ol'; lines: string[]; start?: number };

/** 渲染基础 Markdown；所有内容均为 React 文本节点，不使用原始 HTML。 */
function renderInline(text: string): ReactNode[] {
  return text.split(INLINE_TOKEN).map((part, index) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index}>{renderInline(part.slice(2, -2))}</strong>;
    }
    return <Fragment key={index}>{part}</Fragment>;
  });
}

function parseBlocks(content: string): Block[] {
  const blocks: Block[] = [];
  let inCode = false;
  let separated = true;

  for (const line of content.replace(/\r\n/g, '\n').split('\n')) {
    if (FENCE.test(line)) {
      if (!inCode) blocks.push({ kind: 'code', lines: [] });
      inCode = !inCode;
      separated = true;
      continue;
    }
    if (inCode) {
      blocks[blocks.length - 1].lines.push(line);
      continue;
    }
    if (!line.trim()) {
      separated = true;
      continue;
    }

    const bullet = line.match(BULLET);
    const ordered = line.match(ORDERED);
    const heading = line.match(HEADING);
    const last = blocks[blocks.length - 1];

    if (heading) {
      blocks.push({ kind: 'heading', lines: [heading[1]] });
    } else if (bullet || ordered) {
      const kind = bullet ? 'ul' : 'ol';
      const text = bullet ? bullet[1] : ordered![2];
      if (last?.kind === kind) last.lines.push(text);
      else blocks.push({
        kind,
        lines: [text],
        start: ordered ? Number(ordered[1]) : undefined,
      });
    } else if (last?.kind === 'paragraph' && !separated) {
      last.lines.push(line);
    } else {
      blocks.push({ kind: 'paragraph', lines: [line] });
    }
    separated = false;
  }
  return blocks;
}

function withBreaks(lines: string[]) {
  return lines.map((line, index) => (
    <Fragment key={index}>
      {index > 0 && <br />}
      {renderInline(line)}
    </Fragment>
  ));
}

export default function MarkdownText({ content }: { content: string }) {
  return (
    <div className="markdown">
      {parseBlocks(content).map((block, index) => {
        switch (block.kind) {
          case 'ul':
            return <ul key={index}>{block.lines.map((line, i) => <li key={i}>{renderInline(line)}</li>)}</ul>;
          case 'ol':
            return (
              <ol key={index} start={block.start}>
                {block.lines.map((line, i) => <li key={i}>{renderInline(line)}</li>)}
              </ol>
            );
          case 'heading':
            return <h4 key={index}>{renderInline(block.lines[0])}</h4>;
          case 'code':
            return <pre key={index}><code>{block.lines.join('\n')}</code></pre>;
          default:
            return <p key={index}>{withBreaks(block.lines)}</p>;
        }
      })}
    </div>
  );
}
