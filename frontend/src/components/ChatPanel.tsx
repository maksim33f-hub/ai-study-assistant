import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AlertTriangle, ArrowUp, ChevronDown, MessageCircle, PanelBottomClose, Sparkles, X } from 'lucide-react';
import type { ChatMessage, SourceReference } from '../types';
import { CitationText } from '../utils/content';

export default function ChatPanel({
  messages,
  onSend,
  sending,
  onOpenSource,
  disabled,
  warning = '',
  onDismissWarning,
}: {
  messages: ChatMessage[];
  onSend: (text: string) => Promise<void>;
  sending: boolean;
  onOpenSource: (source: SourceReference) => void;
  disabled: boolean;
  warning?: string;
  onDismissWarning?: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [draft, setDraft] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (expanded && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [expanded, messages, sending]);

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || sending || disabled) return;
    setDraft('');
    await onSend(text);
    inputRef.current?.focus();
  };

  return (
    <section className={`chat-dock ${expanded ? 'chat-expanded' : ''}`}>
      {expanded && (
        <>
          <div className="chat-header">
            <div className="chat-avatar"><Sparkles size={16} /></div>
            <div className="chat-header-copy"><strong>AI-помощник</strong><span>Отвечает по материалам выбранной книги</span></div>
            <span className="chat-context-pill">RAG · Источники</span>
            <button className="icon-button" onClick={() => setExpanded(false)} title="Свернуть чат"><ChevronDown size={18} /></button>
          </div>
          <div className="chat-messages" ref={listRef}>
            {warning && (
              <div className="model-warning model-warning--chat" role="alert">
                <AlertTriangle size={17} />
                <div><strong>Модель сейчас недоступна</strong><p>{warning}</p></div>
                {onDismissWarning && <button className="notice-dismiss" onClick={onDismissWarning} title="Закрыть предупреждение"><X size={15} /></button>}
              </div>
            )}
            {messages.length === 0 ? (
              <div className="chat-welcome"><div className="chat-welcome-mark"><Sparkles size={21} /></div><strong>Разберём сложную тему вместе</strong><p>Задайте вопрос по книге. Ответ будет опираться на найденные фрагменты и содержать ссылки на страницы.</p><div className="suggestion-row"><button onClick={() => setDraft('Объясни главную идею этой книги простыми словами')}>Объясни главную идею</button><button onClick={() => setDraft('Какие определения важно запомнить?')}>Важные определения</button></div></div>
            ) : messages.map((message) => (
              <div className={`chat-message chat-${message.role}`} key={message.id}>
                {message.role === 'assistant' && <div className="message-avatar"><Sparkles size={14} /></div>}
                <div className="message-body">
                  <div className="message-meta">{message.role === 'user' ? 'Вы' : 'AI-помощник'}</div>
                  {message.role === 'assistant' ? (
                    <CitationText content={message.content} sources={message.sources ?? []} onOpenSource={onOpenSource} />
                  ) : <p>{message.content}</p>}
                  {message.role === 'assistant' && Boolean(message.sources?.length) && (
                    <div className="message-sources"><span>ИСТОЧНИКИ</span>{message.sources!.map((source, index) => <button key={`${source.id}-${index}`} onClick={() => onOpenSource(source)}>{source.label || `[S${index + 1}]`} · стр. {source.page_number ?? source.page_start ?? '—'}</button>)}</div>
                  )}
                </div>
              </div>
            ))}
            {sending && <div className="chat-message chat-assistant"><div className="message-avatar"><Sparkles size={14} /></div><div className="typing-indicator"><i /><i /><i /></div></div>}
          </div>
        </>
      )}
      <form className="chat-composer" onSubmit={submit}>
        {!expanded && <div className="composer-leading"><MessageCircle size={18} /><span>Задайте вопрос по книге...</span></div>}
        <textarea
          ref={inputRef}
          value={draft}
          onChange={(event) => { setDraft(event.target.value); if (event.target.value.length > 0) setExpanded(true); }}
          onFocus={() => setExpanded(true)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void submit(); }
          }}
          placeholder={disabled ? 'Сначала выберите обработанную книгу' : 'Спросите что-нибудь по содержанию книги...'}
          rows={expanded ? 2 : 1}
          disabled={disabled}
        />
        <div className="composer-actions">
          {expanded && <span className="composer-hint">Enter — отправить · Shift + Enter — новая строка</span>}
          {expanded && <button type="button" className="icon-button composer-minimize" onClick={() => setExpanded(false)} title="Свернуть"><PanelBottomClose size={16} /></button>}
          <button type="submit" className="send-button" disabled={!draft.trim() || sending || disabled} title="Отправить"><ArrowUp size={18} /></button>
        </div>
      </form>
      {!expanded && <div className="chat-dock-caption"><span>AI Study Assistant</span><span>Ответы основаны на содержании книги</span></div>}
    </section>
  );
}
