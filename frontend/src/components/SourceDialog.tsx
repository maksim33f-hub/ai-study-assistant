import { BookOpen, FileText, X } from 'lucide-react';
import type { SourceReference } from '../types';

export default function SourceDialog({
  source,
  fullText,
  loading,
  onClose,
}: {
  source: SourceReference | null;
  fullText: string;
  loading: boolean;
  onClose: () => void;
}) {
  if (!source) return null;
  const page = source.page_number ?? source.page_start;
  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="source-dialog" role="dialog" aria-modal="true" aria-label="Источник ответа">
        <div className="dialog-header"><div className="dialog-title-icon"><FileText size={18} /></div><div><strong>Источник {source.label}</strong><span>Фрагмент исходного учебного материала</span></div><button className="icon-button" onClick={onClose}><X size={18} /></button></div>
        <div className="source-meta-grid">
          <div><span>ГЛАВА</span><strong>{source.chapter_title || 'Раздел книги'}</strong></div>
          <div><span>СТРАНИЦА</span><strong>{page ? `Страница ${page}${source.page_end && source.page_end !== page ? `–${source.page_end}` : ''}` : 'Не указана'}</strong></div>
        </div>
        <div className="source-text-label"><BookOpen size={15} /> Текст из книги</div>
        <div className="source-text-content">{loading ? <div className="tree-loading"><span className="spinner" />Загружаем фрагмент...</div> : fullText || source.text || 'Текст источника не был передан API.'}</div>
        <div className="dialog-footer"><span>Источник привязан к конкретному фрагменту книги</span><button className="secondary-button" onClick={onClose}>Закрыть</button></div>
      </section>
    </div>
  );
}
