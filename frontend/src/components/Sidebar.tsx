import { useRef } from 'react';
import { BookOpen, Plus, Search, Trash2, Library, Sparkles, PanelLeftClose, PanelLeftOpen, FileText } from 'lucide-react';
import type { Book } from '../types';

function statusText(status: string) {
  switch (status) {
    case 'completed': return 'Готова';
    case 'processing': return 'Обработка';
    case 'pending': return 'В очереди';
    case 'failed': return 'Ошибка';
    default: return status || 'Неизвестно';
  }
}

export default function Sidebar({
  books,
  selectedBookId,
  onSelectBook,
  onUpload,
  onDeleteBook,
  collapsed,
  onToggle,
}: {
  books: Book[];
  selectedBookId: string | null;
  onSelectBook: (book: Book) => void;
  onUpload: (file: File) => void;
  onDeleteBook: (book: Book) => void;
  collapsed: boolean;
  onToggle: () => void;
}) {
  const fileInput = useRef<HTMLInputElement>(null);

  return (
    <aside className={`sidebar ${collapsed ? 'sidebar-collapsed' : ''}`}>
      <div className="sidebar-brand">
        <div className="brand-mark"><Sparkles size={18} strokeWidth={2.2} /></div>
        {!collapsed && <div className="brand-copy"><strong>Studyspace</strong><span>AI study assistant</span></div>}
        <button className="icon-button sidebar-collapse" onClick={onToggle} title={collapsed ? 'Развернуть панель' : 'Свернуть панель'}>
          {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
        </button>
      </div>

      <button className="new-book-button" onClick={() => fileInput.current?.click()} title="Добавить книгу">
        <Plus size={17} /> {!collapsed && <span>Добавить книгу</span>}
      </button>
      <input
        ref={fileInput}
        type="file"
        accept="application/pdf,.pdf"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) onUpload(file);
          event.currentTarget.value = '';
        }}
      />

      {!collapsed ? (
        <>
          <div className="sidebar-section-heading"><span>МОЯ БИБЛИОТЕКА</span><span className="count-badge">{books.length}</span></div>
          <div className="library-search"><Search size={15} /><span>Ваши учебники</span></div>
          <div className="book-list">
            {books.length === 0 ? (
              <div className="sidebar-empty"><Library size={22} /><span>Библиотека пока пуста</span><small>Добавьте первый PDF-файл</small></div>
            ) : books.map((book) => (
              <div key={book.id} className={`book-list-item ${selectedBookId === book.id ? 'active' : ''}`}>
                <button className="book-select" onClick={() => onSelectBook(book)}>
                  <span className="book-icon"><BookOpen size={17} /></span>
                  <span className="book-item-copy">
                    <strong title={book.title}>{book.title}</strong>
                    <small><span className={`status-dot status-${book.processing_status}`} />{statusText(book.processing_status)}</small>
                  </span>
                </button>
                <button className="book-delete" onClick={() => onDeleteBook(book)} title="Удалить книгу"><Trash2 size={14} /></button>
              </div>
            ))}
          </div>
          <div className="sidebar-bottom-note"><div className="sidebar-note-icon"><FileText size={16} /></div><div><strong>Ваше пространство</strong><span>Материалы остаются в вашей библиотеке</span></div></div>
        </>
      ) : (
        <div className="collapsed-library-icon" title="Библиотека"><Library size={19} /></div>
      )}
      <div className="sidebar-footer"><span className="online-dot" />{!collapsed && <span>Локальный сервер</span>}</div>
    </aside>
  );
}
