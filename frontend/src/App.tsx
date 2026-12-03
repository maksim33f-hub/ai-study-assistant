import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle, AlertTriangle, ArrowDownToLine, BookOpen, Check, CircleHelp,
  Clock3, FileText, GraduationCap, Info, LoaderCircle, RefreshCw,
  Sparkles, WandSparkles, X,
} from 'lucide-react';
import Sidebar from './components/Sidebar';
import ChapterTree from './components/ChapterTree';
import ChatPanel from './components/ChatPanel';
import SourceDialog from './components/SourceDialog';
import {
  deleteBook, generateSummary, getBook, getBooks, getChapterTree,
  getSource, normalizeSources, sendChatMessage, uploadBook,
  isModelUnavailableError, LLM_UNAVAILABLE_MESSAGE,
} from './api/client';
import type { Book, Chapter, ChatMessage, SourceReference } from './types';
import { extractSummarySections, MarkdownContent } from './utils/content';

function statusLabel(status: string) {
  switch (status) {
    case 'completed': return 'Готова к изучению';
    case 'processing': return 'Идёт обработка';
    case 'pending': return 'Ожидает обработки';
    case 'failed': return 'Не удалось обработать';
    default: return 'Статус неизвестен';
  }
}

function formatDate(value?: string) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' }).format(date);
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'Произошла неизвестная ошибка.';
}

function getAllChapterIds(chapters: Chapter[]): string[] {
  return chapters.flatMap((chapter) => [chapter.id, ...getAllChapterIds(chapter.children)]);
}

function getPayloadText(payload: unknown): string {
  if (typeof payload === 'string') return payload;
  if (!payload || typeof payload !== 'object') return '';
  const row = payload as Record<string, unknown>;
  if (typeof row.text === 'string') return row.text;
  if (typeof row.content === 'string') return row.content;
  if (typeof row.chunk_text === 'string') return row.chunk_text;
  if (row.chunk && typeof row.chunk === 'object') return getPayloadText(row.chunk);
  if (row.data && typeof row.data === 'object') return getPayloadText(row.data);
  return '';
}

export default function App() {
  const [books, setBooks] = useState<Book[]>([]);
  const [selectedBookId, setSelectedBookId] = useState<string | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [selectedChapterIds, setSelectedChapterIds] = useState<Set<string>>(new Set());
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [summarySections, setSummarySections] = useState<ReturnType<typeof extractSummarySections>>([]);
  const [summaryRaw, setSummaryRaw] = useState('');
  const [loadingBooks, setLoadingBooks] = useState(true);
  const [loadingChapters, setLoadingChapters] = useState(false);
  const [generatingSummary, setGeneratingSummary] = useState(false);
  const [sendingMessage, setSendingMessage] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [error, setError] = useState('');
  const [llmWarning, setLlmWarning] = useState<{ message: string; area: 'summary' | 'chat' } | null>(null);
  const [toast, setToast] = useState('');
  const [source, setSource] = useState<SourceReference | null>(null);
  const [sourceText, setSourceText] = useState('');
  const [sourceLoading, setSourceLoading] = useState(false);
  const [summaryUpdatedAt, setSummaryUpdatedAt] = useState<string | null>(null);

  const selectedBook = useMemo(() => books.find((book) => book.id === selectedBookId) ?? null, [books, selectedBookId]);
  const bookReady = selectedBook?.processing_status === 'completed';
  const selectedChapterCount = selectedChapterIds.size;
  const pageCountLabel = selectedBook?.page_count ? `${selectedBook.page_count} страниц` : 'PDF-документ';

  const refreshBooks = useCallback(async (keepSelection = true) => {
    const data = await getBooks();
    setBooks(data);
    if (!keepSelection || !selectedBookId || !data.some((book) => book.id === selectedBookId)) {
      setSelectedBookId(data[0]?.id ?? null);
    }
    return data;
  }, [selectedBookId]);

  useEffect(() => {
    let active = true;
    getBooks()
      .then((data) => {
        if (!active) return;
        setBooks(data);
        setSelectedBookId((current) => current && data.some((book) => book.id === current) ? current : data[0]?.id ?? null);
      })
      .catch((cause) => { if (active) setError(errorText(cause)); })
      .finally(() => { if (active) setLoadingBooks(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedBookId) {
      setChapters([]);
      setSelectedChapterIds(new Set());
      setSummarySections([]);
      setSummaryRaw('');
      setMessages([]);
      return;
    }
    let active = true;
    setChapters([]);
    setSelectedChapterIds(new Set());
    setSummarySections([]);
    setSummaryRaw('');
    setMessages([]);
    setLlmWarning(null);
    setError('');
    setLoadingChapters(true);
    getBook(selectedBookId)
      .then((book) => {
        if (!active) return;
        setBooks((current) => current.map((item) => item.id === book.id ? book : item));
        if (book.processing_status === 'completed') {
          return getChapterTree(selectedBookId).then((tree) => { if (active) setChapters(tree); });
        }
        return undefined;
      })
      .catch((cause) => { if (active) setError(errorText(cause)); })
      .finally(() => { if (active) setLoadingChapters(false); });
    return () => { active = false; };
  }, [selectedBookId, selectedBook?.processing_status]);

  useEffect(() => {
    const needsRefresh = books.some((book) => book.processing_status === 'pending' || book.processing_status === 'processing');
    if (!needsRefresh) return;
    const timer = window.setInterval(() => {
      void refreshBooks(true).catch(() => undefined);
    }, 3500);
    return () => window.clearInterval(timer);
  }, [books, refreshBooks]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(''), 3500);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const handleUpload = async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setError('Поддерживаются только PDF-файлы.');
      return;
    }
    setUploading(true);
    setError('');
    try {
      const uploaded = await uploadBook(file);
      await refreshBooks(false);
      setSelectedBookId(uploaded.id);
      setToast('Книга добавлена. Началась обработка PDF.');
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteBook = async (book: Book) => {
    const accepted = window.confirm(`Удалить «${book.title}» из библиотеки? Будут удалены запись, PDF и векторные фрагменты.`);
    if (!accepted) return;
    setError('');
    try {
      await deleteBook(book.id);
      const next = books.filter((item) => item.id !== book.id);
      setBooks(next);
      if (selectedBookId === book.id) setSelectedBookId(next[0]?.id ?? null);
      setToast('Книга удалена из библиотеки.');
    } catch (cause) {
      setError(errorText(cause));
    }
  };

  const toggleChapterSelection = (ids: string[], checked: boolean) => {
    setSelectedChapterIds((current) => {
      const next = new Set(current);
      ids.forEach((id) => checked ? next.add(id) : next.delete(id));
      return next;
    });
  };

  const handleGenerateSummary = async () => {
    if (!selectedBookId || !bookReady) return;
    setGeneratingSummary(true);
    setError('');
    setLlmWarning(null);
    try {
      const response = await generateSummary(selectedBookId, [...selectedChapterIds]);
      const parsed = extractSummarySections(response);
      setSummarySections(parsed);
      setSummaryRaw(parsed.length ? '' : getPayloadText(response) || (typeof response === 'string' ? response : ''));
      if (!parsed.length && !getPayloadText(response)) {
        throw new Error('Backend вернул ответ, но frontend не смог распознать поле саммари. Проверь схему ответа POST /api/v1/summaries/ в Swagger.');
      }
      setSummaryUpdatedAt(new Date().toISOString());
      setToast('Саммари успешно сформировано.');
    } catch (cause) {
      if (isModelUnavailableError(cause)) {
        setLlmWarning({ message: LLM_UNAVAILABLE_MESSAGE, area: 'summary' });
      } else {
        setError(errorText(cause));
      }
    } finally {
      setGeneratingSummary(false);
    }
  };

  const openSource = async (sourceRef: SourceReference) => {
    setSource(sourceRef);
    setSourceText(sourceRef.text ?? '');
    setSourceLoading(Boolean(sourceRef.chunk_id));
    if (!sourceRef.chunk_id) return;
    try {
      const response = await getSource(sourceRef.chunk_id);
      const text = getPayloadText(response);
      if (text) setSourceText(text);
    } catch {
      // Источник уже содержит локальный фрагмент; сохраняем его, даже если endpoint недоступен.
    } finally {
      setSourceLoading(false);
    }
  };

  const handleSendMessage = async (text: string) => {
    if (!selectedBookId || !bookReady) return;
    const userMessage: ChatMessage = { id: crypto.randomUUID(), role: 'user', content: text };
    const previous = messages;
    setMessages((current) => [...current, userMessage]);
    setSendingMessage(true);
    setError('');
    setLlmWarning(null);
    try {
      const response = await sendChatMessage({
        bookId: selectedBookId,
        message: text,
        chapterIds: [...selectedChapterIds],
        history: previous.slice(-8).map((message) => ({ role: message.role, content: message.content })),
      });
      const payload = response && typeof response === 'object' ? response as Record<string, unknown> : {};
      const answer = String(payload.answer ?? payload.response ?? payload.message ?? payload.content ?? payload.result ?? (typeof response === 'string' ? response : ''));
      const sources = normalizeSources(payload.sources ?? payload.source_documents ?? payload.references);
      if (!answer) throw new Error('Ответ получен, но поле answer не найдено. Проверь схему ответа POST /api/v1/chat/ в Swagger.');
      setMessages((current) => [...current, { id: crypto.randomUUID(), role: 'assistant', content: answer, sources }]);
    } catch (cause) {
      setMessages((current) => current.filter((message) => message.id !== userMessage.id));
      if (isModelUnavailableError(cause)) {
        setLlmWarning({ message: LLM_UNAVAILABLE_MESSAGE, area: 'chat' });
      } else {
        setError(errorText(cause));
      }
    } finally {
      setSendingMessage(false);
    }
  };

  const clearError = () => { setError(''); setLlmWarning(null); };
  const allChapterIds = getAllChapterIds(chapters);
  const wholeBookSelected = selectedChapterIds.size === 0 || (allChapterIds.length > 0 && selectedChapterIds.size >= allChapterIds.length);

  return (
    <div className="app-shell">
      <Sidebar
        books={books}
        selectedBookId={selectedBookId}
        onSelectBook={(book) => setSelectedBookId(book.id)}
        onUpload={(file) => void handleUpload(file)}
        onDeleteBook={(book) => void handleDeleteBook(book)}
        collapsed={sidebarCollapsed}
        onToggle={() => setSidebarCollapsed((value) => !value)}
      />

      <main className="main-shell">
        <header className="topbar">
          <div className="breadcrumbs"><span>Рабочее пространство</span><span className="breadcrumb-separator">/</span><strong>{selectedBook?.title ?? 'Моя библиотека'}</strong></div>
          <div className="topbar-actions">
            <div className="connection-indicator"><span className="online-dot" />API workspace</div>
            <button className="topbar-help" onClick={() => setToast('Выберите книгу, отметьте нужные главы и сформируйте саммари. Вопросы можно задавать в чате внизу страницы.')}><CircleHelp size={17} /><span>Помощь</span></button>
            <div className="user-avatar">S</div>
          </div>
        </header>

        <div className="workspace-scroll">
          {error && <div className="error-banner"><AlertCircle size={17} /><span>{error}</span><button onClick={clearError}><X size={15} /></button></div>}
          {uploading && <div className="upload-progress"><LoaderCircle size={16} className="spin" />Загружаем PDF в библиотеку...</div>}

          {!selectedBook ? (
            <div className="welcome-screen">
              <div className="welcome-orb"><GraduationCap size={34} /></div>
              <span className="eyebrow">AI STUDY ASSISTANT</span>
              <h1>Ваше пространство<br />для глубокого изучения</h1>
              <p>Загрузите учебник, выделите интересующие главы и получите структурированное объяснение сложного материала.</p>
              <button className="primary-button" onClick={() => document.querySelector<HTMLInputElement>('.sidebar input[type=file]')?.click()}><ArrowDownToLine size={17} />Добавить первый учебник</button>
              <div className="welcome-features"><span><BookOpen size={15} />Работа с книгами</span><span><WandSparkles size={15} />Умные саммари</span><span><Sparkles size={15} />Ответы с источниками</span></div>
              {loadingBooks && <div className="tree-loading"><span className="spinner" />Загружаем библиотеку...</div>}
            </div>
          ) : (
            <div className="workspace-content">
              <section className="book-heading">
                <div className="book-heading-main">
                  <div className="book-cover"><BookOpen size={27} /></div>
                  <div className="book-heading-copy">
                    <div className="eyebrow">ТЕКУЩАЯ КНИГА</div>
                    <h1>{selectedBook.title}</h1>
                    <div className="book-meta"><span><FileText size={14} />{pageCountLabel}</span>{selectedBook.created_at && <span><Clock3 size={14} />Добавлена {formatDate(selectedBook.created_at)}</span>}</div>
                  </div>
                </div>
                <div className={`book-status status-label-${selectedBook.processing_status}`}>
                  <span className={`status-dot status-${selectedBook.processing_status}`} />{statusLabel(selectedBook.processing_status)}
                  {(selectedBook.processing_status === 'processing' || selectedBook.processing_status === 'pending') && <LoaderCircle size={14} className="spin" />}
                  {selectedBook.processing_status === 'failed' && <button className="status-refresh" onClick={() => void refreshBooks(true)} title="Обновить статус"><RefreshCw size={13} /></button>}
                </div>
              </section>

              {selectedBook.processing_status === 'processing' || selectedBook.processing_status === 'pending' ? (
                <div className="processing-banner"><div className="processing-icon"><LoaderCircle className="spin" size={19} /></div><div><strong>Подготавливаем учебник к работе</strong><p>Извлекаем текст, определяем главы и создаём поисковые представления. Статус обновится автоматически.</p></div></div>
              ) : selectedBook.processing_status === 'failed' ? (
                <div className="processing-banner failed-banner"><div className="processing-icon"><AlertCircle size={19} /></div><div><strong>Не удалось обработать эту книгу</strong><p>Проверьте статус backend и журналы FastAPI. После исправления можно удалить книгу и загрузить файл повторно.</p></div></div>
              ) : (
                <div className="study-layout">
                  <div className="study-sidebar-column">
                    <ChapterTree chapters={chapters} selectedIds={selectedChapterIds} onSelectionChange={toggleChapterSelection} loading={loadingChapters} />
                    <div className="selection-note"><Info size={15} /><span>{wholeBookSelected ? 'Саммари будет создано по всей книге.' : `В выборку включено ${selectedChapterCount} разделов.`}</span></div>
                  </div>

                  <section className="summary-column">
                    <div className="summary-toolbar">
                      <div><div className="eyebrow">ВАША УЧЕБНАЯ ЗАПИСКА</div><h2>Саммари материала</h2></div>
                      <button className="primary-button generate-button" onClick={() => void handleGenerateSummary()} disabled={generatingSummary || !bookReady}>
                        {generatingSummary ? <LoaderCircle size={16} className="spin" /> : <Sparkles size={16} />}
                        {generatingSummary ? 'Формируем...' : 'Создать саммари'}
                      </button>
                    </div>

                    {llmWarning?.area === 'summary' && (
                      <div className="model-warning model-warning--summary" role="alert">
                        <AlertTriangle size={18} />
                        <div><strong>Модель сейчас недоступна</strong><p>{llmWarning.message}</p></div>
                        <button className="notice-dismiss" onClick={clearError} title="Закрыть предупреждение"><X size={15} /></button>
                      </div>
                    )}

                    {generatingSummary ? (
                      <div className="summary-loading-card"><div className="summary-loading-art"><WandSparkles size={25} /></div><strong>Собираем главное из материала</strong><p>AI анализирует фрагменты книги и формирует структурированное объяснение. Это может занять некоторое время.</p><div className="loading-lines"><i /><i /><i /></div></div>
                    ) : summarySections.length || summaryRaw ? (
                      <div className="summary-results">
                        {summaryUpdatedAt && <div className="summary-updated"><Check size={14} />Обновлено только что</div>}
                        {summarySections.map((section, index) => (
                          <article className="summary-card" key={`${section.title}-${index}`}>
                            <div className="summary-card-heading"><span className="summary-number">{String(index + 1).padStart(2, '0')}</span><div><h3>{section.title}</h3>{section.chapterId && <span className="summary-muted">Саммари выбранного раздела</span>}</div></div>
                            <MarkdownContent content={section.content} />
                            {section.sources.length > 0 && <div className="summary-source-row"><span>ИСТОЧНИКИ</span>{section.sources.map((item, sourceIndex) => <button key={`${item.id}-${sourceIndex}`} onClick={() => void openSource(item)}>{item.label} · стр. {item.page_number ?? item.page_start ?? '—'}</button>)}</div>}
                          </article>
                        ))}
                        {summaryRaw && <article className="summary-card"><MarkdownContent content={summaryRaw} /></article>}
                      </div>
                    ) : (
                      <div className="summary-empty-card">
                        <div className="empty-illustration"><div className="empty-paper paper-back" /><div className="empty-paper paper-front"><span /><span /><span /><i /></div><div className="empty-sparkle"><Sparkles size={16} /></div></div>
                        <span className="eyebrow">ПЕРВЫЙ ШАГ К ПОНИМАНИЮ</span>
                        <h3>Здесь появится главное из книги</h3>
                        <p>Выберите главы слева или оставьте выбор пустым, чтобы создать саммари всей книги. Мы выделим ключевые идеи, определения и взаимосвязи.</p>
                        <button className="text-action" onClick={() => void handleGenerateSummary()} disabled={generatingSummary}><Sparkles size={15} />Сформировать саммари всей книги</button>
                      </div>
                    )}
                  </section>
                </div>
              )}
            </div>
          )}
        </div>

        {selectedBook && <ChatPanel messages={messages} onSend={handleSendMessage} sending={sendingMessage} onOpenSource={(item) => void openSource(item)} disabled={!bookReady} warning={llmWarning?.area === 'chat' ? llmWarning.message : ''} onDismissWarning={clearError} />}
      </main>

      {toast && <div className="toast-message"><Check size={16} />{toast}<button onClick={() => setToast('')}><X size={14} /></button></div>}
      <SourceDialog source={source} fullText={sourceText} loading={sourceLoading} onClose={() => { setSource(null); setSourceText(''); }} />
    </div>
  );
}
