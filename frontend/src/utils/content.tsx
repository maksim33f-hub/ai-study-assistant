import type { ReactNode } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import type { SourceReference } from '../types';

export function MarkdownContent({ content }: { content: string }) {
  return (
    <div className="markdown-content">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
        {content || ''}
      </ReactMarkdown>
    </div>
  );
}

export function CitationText({
  content,
  sources,
  onOpenSource,
}: {
  content: string;
  sources: SourceReference[];
  onOpenSource: (source: SourceReference) => void;
}) {
  const lookup = new Map(sources.map((source, index) => [source.label || `[S${index + 1}]`, source]));
  const parts: ReactNode[] = [];
  const matcher = /(\[S\d+\])/g;
  content.split(matcher).forEach((part, index) => {
    const source = lookup.get(part);
    if (source) {
      parts.push(
        <button className="inline-citation" key={`${part}-${index}`} onClick={() => onOpenSource(source)} title="Открыть источник">
          {part}
        </button>,
      );
    } else {
      parts.push(<ReactMarkdown key={index} remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{part}</ReactMarkdown>);
    }
  });
  return <div className="markdown-content citation-content">{parts}</div>;
}

export function extractSummarySections(payload: unknown): { title: string; content: string; chapterId?: string; sources: SourceReference[] }[] {
  const record = payload && typeof payload === 'object' && !Array.isArray(payload) ? payload as Record<string, unknown> : {};
  const rawSections = Array.isArray(payload)
    ? payload
    : (Array.isArray(record.summaries) ? record.summaries : Array.isArray(record.sections) ? record.sections : []);
  if (rawSections.length) {
    return rawSections.map((item, index) => {
      const row = item && typeof item === 'object' ? item as Record<string, unknown> : {};
      return {
        title: String(row.chapter_title ?? row.title ?? row.name ?? `Раздел ${index + 1}`),
        content: String(row.summary ?? row.content ?? row.text ?? row.markdown ?? ''),
        chapterId: typeof row.chapter_id === 'string' ? row.chapter_id : undefined,
        sources: normalizeSourceList(row.sources),
      };
    }).filter((section) => section.content);
  }
  const content = String(record.summary ?? record.content ?? record.text ?? record.markdown ?? record.result ?? '');
  return content ? [{ title: String(record.title ?? 'Саммари книги'), content, sources: normalizeSourceList(record.sources) }] : [];
}

function normalizeSourceList(value: unknown): SourceReference[] {
  if (!Array.isArray(value)) return [];
  return value.map((item, index) => {
    const row = item && typeof item === 'object' ? item as Record<string, unknown> : {};
    return {
      id: String(row.id ?? row.chunk_id ?? `sum-source-${index}`),
      chunk_id: String(row.chunk_id ?? row.document_chunk_id ?? (/^S\d+$/i.test(String(row.id ?? '')) ? '' : row.id) ?? ''),
      label: (() => { const raw = String(row.label ?? row.ref ?? row.source_id ?? `[S${index + 1}]`); return /^S\d+$/i.test(raw) ? `[${raw.toUpperCase()}]` : raw; })(),
      page_number: typeof row.page_number === 'number' ? row.page_number : undefined,
      page_start: typeof row.page_start === 'number' ? row.page_start : undefined,
      page_end: typeof row.page_end === 'number' ? row.page_end : undefined,
      chapter_id: typeof row.chapter_id === 'string' ? row.chapter_id : undefined,
      chapter_title: typeof row.chapter_title === 'string' ? row.chapter_title : undefined,
      text: typeof row.text === 'string' ? row.text : undefined,
    };
  });
}
