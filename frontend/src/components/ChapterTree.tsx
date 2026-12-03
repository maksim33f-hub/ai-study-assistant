import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, BookMarked, CheckSquare, Square, Search, ListTree } from 'lucide-react';
import type { Chapter } from '../types';

function flattenIds(chapter: Chapter): string[] {
  return [chapter.id, ...chapter.children.flatMap(flattenIds)];
}

function ChapterNode({
  chapter,
  selected,
  onToggle,
  depth = 0,
}: {
  chapter: Chapter;
  selected: Set<string>;
  onToggle: (ids: string[], checked: boolean) => void;
  depth?: number;
}) {
  const [expanded, setExpanded] = useState(depth < 1);
  const hasChildren = chapter.children.length > 0;
  const allIds = flattenIds(chapter);
  const selectedCount = allIds.filter((id) => selected.has(id)).length;
  const checked = selectedCount === allIds.length;
  const partial = selectedCount > 0 && !checked;

  return (
    <div className="chapter-node">
      <div className={`chapter-row ${selected.has(chapter.id) ? 'chapter-row-selected' : ''}`} style={{ paddingLeft: `${depth * 17 + 5}px` }}>
        <button
          className="chapter-expand"
          onClick={() => setExpanded(!expanded)}
          aria-label={expanded ? 'Свернуть раздел' : 'Развернуть раздел'}
        >
          {hasChildren ? (expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />) : <span className="chapter-leaf-dot" />}
        </button>
        <button className={`chapter-check ${checked ? 'is-checked' : ''} ${partial ? 'is-partial' : ''}`} onClick={() => onToggle(allIds, !checked)} aria-label="Выбрать раздел">
          {checked ? <CheckSquare size={15} /> : partial ? <span className="partial-check" /> : <Square size={15} />}
        </button>
        <button className="chapter-title-button" onClick={() => onToggle(allIds, !checked)} title={chapter.title}>
          <span className="chapter-title">{chapter.title}</span>
          <span className="chapter-page">{chapter.start_page}{chapter.end_page !== chapter.start_page ? `–${chapter.end_page}` : ''}</span>
        </button>
      </div>
      {hasChildren && expanded && (
        <div className="chapter-children">
          {chapter.children.map((child) => <ChapterNode key={child.id} chapter={child} selected={selected} onToggle={onToggle} depth={depth + 1} />)}
        </div>
      )}
    </div>
  );
}

export default function ChapterTree({
  chapters,
  selectedIds,
  onSelectionChange,
  loading,
}: {
  chapters: Chapter[];
  selectedIds: Set<string>;
  onSelectionChange: (ids: string[], checked: boolean) => void;
  loading: boolean;
}) {
  const [filter, setFilter] = useState('');
  const visible = useMemo(() => {
    if (!filter.trim()) return chapters;
    const term = filter.toLocaleLowerCase();
    const prune = (nodes: Chapter[]): Chapter[] => nodes.flatMap((node) => {
      const children = prune(node.children);
      if (node.title.toLocaleLowerCase().includes(term) || children.length) return [{ ...node, children }];
      return [];
    });
    return prune(chapters);
  }, [chapters, filter]);

  const total = useMemo(() => {
    const count = (nodes: Chapter[]): number => nodes.reduce((sum, node) => sum + 1 + count(node.children), 0);
    return count(chapters);
  }, [chapters]);

  return (
    <section className="chapter-card">
      <div className="section-card-heading">
        <div className="section-heading-icon"><ListTree size={17} /></div>
        <div className="section-heading-copy"><strong>Структура книги</strong><span>{total ? `${total} разделов` : 'Главы и подразделы'}</span></div>
        <span className="selected-count">{selectedIds.size} выбрано</span>
      </div>
      <div className="chapter-search"><Search size={14} /><input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Найти главу..." /></div>
      <div className="chapter-tree-scroll">
        {loading ? <div className="tree-loading"><span className="spinner" />Загружаем структуру...</div> : chapters.length === 0 ? (
          <div className="tree-empty"><BookMarked size={22} /><span>Структура пока не найдена</span><small>Проверьте статус обработки книги</small></div>
        ) : visible.length === 0 ? <div className="tree-empty">Ничего не найдено</div> : visible.map((chapter) => (
          <ChapterNode key={chapter.id} chapter={chapter} selected={selectedIds} onToggle={onSelectionChange} />
        ))}
      </div>
      <div className="chapter-card-footer"><span>Отметьте главы, которые хотите изучить</span><button onClick={() => onSelectionChange(chapters.flatMap(flattenIds), true)} disabled={!chapters.length}>Выбрать все</button><button onClick={() => onSelectionChange(chapters.flatMap(flattenIds), false)} disabled={!selectedIds.size}>Вся книга</button></div>
    </section>
  );
}
