import type { Book, Chapter, SourceReference } from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '');

export const LLM_UNAVAILABLE_MESSAGE =
  'Модель сейчас недоступна. Проверьте подключение к LLM API и настройки LLM_API_KEY в файле .env, затем попробуйте снова.';

export function isModelUnavailableError(error: unknown): boolean {
  return Boolean(
    error &&
    typeof error === 'object' &&
    'code' in error &&
    (error as { code?: string }).code === 'LLM_UNAVAILABLE'
  );
}

type JsonRecord = Record<string, unknown>;

function asRecord(value: unknown): JsonRecord {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as JsonRecord : {};
}

function unwrapList(value: unknown): unknown[] {
  if (Array.isArray(value)) return value;
  const record = asRecord(value);
  for (const key of ['items', 'results', 'books', 'chapters', 'data']) {
    if (Array.isArray(record[key])) return record[key] as unknown[];
  }
  if (record.data && Array.isArray(asRecord(record.data).items)) return asRecord(record.data).items as unknown[];
  return [];
}

function normalizeBook(value: unknown): Book {
  const row = asRecord(value);
  const rawTitle = String(row.title ?? row.original_filename ?? 'Без названия').trim();
  const originalFilename = typeof row.original_filename === 'string' ? row.original_filename : undefined;
  const filenameTitle = originalFilename
    ? originalFilename.replace(/\\/g, '/').split('/').pop()?.replace(/\.pdf$/i, '')
    : undefined;
  // Старые записи могли получить техническое PDF-метаданное имя вроде '# matprob.dvi'.
  // Для таких записей показываем исходное имя загруженного файла.
  const isTechnicalPdfTitle = /^#?\s*[^/\\]+\.dvi$/i.test(rawTitle);
  const displayTitle = isTechnicalPdfTitle && filenameTitle ? filenameTitle : rawTitle;
  return {
    id: String(row.id ?? ''),
    title: displayTitle || 'Без названия',
    original_filename: originalFilename,
    page_count: typeof row.page_count === 'number' ? row.page_count : undefined,
    structure_source: typeof row.structure_source === 'string' ? row.structure_source : undefined,
    processing_status: String(row.processing_status ?? 'unknown'),
    created_at: typeof row.created_at === 'string' ? row.created_at : undefined,
  };
}

function normalizeChapter(value: unknown): Chapter {
  const row = asRecord(value);
  return {
    id: String(row.id ?? ''),
    parent_id: typeof row.parent_id === 'string' ? row.parent_id : null,
    title: String(row.title ?? 'Раздел без названия'),
    level: Number(row.level ?? 1),
    start_page: Number(row.start_page ?? row.page_start ?? 1),
    end_page: Number(row.end_page ?? row.page_end ?? row.start_page ?? 1),
    source: typeof row.source === 'string' ? row.source : undefined,
    sort_order: typeof row.sort_order === 'number' ? row.sort_order : undefined,
    children: Array.isArray(row.children) ? row.children.map(normalizeChapter) : [],
  };
}

function buildTreeFromFlat(input: Chapter[]): Chapter[] {
  const hasParents = input.some((item) => item.parent_id);
  if (hasParents) {
    const nodes = new Map<string, Chapter>();
    input.forEach((item) => nodes.set(item.id, { ...item, children: [] }));
    const roots: Chapter[] = [];
    input.forEach((item) => {
      const node = nodes.get(item.id)!;
      const parent = item.parent_id ? nodes.get(item.parent_id) : undefined;
      if (parent) parent.children.push(node);
      else roots.push(node);
    });
    const sort = (items: Chapter[]) => {
      items.sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0) || a.start_page - b.start_page);
      items.forEach((item) => sort(item.children));
    };
    sort(roots);
    return roots;
  }

  // Совместимость с плоской схемой ChapterResponse, в которой нет parent_id.
  const roots: Chapter[] = [];
  const stack: Chapter[] = [];
  [...input].sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0) || a.start_page - b.start_page).forEach((raw) => {
    const node = { ...raw, children: [] as Chapter[] };
    while (stack.length && stack[stack.length - 1].level >= node.level) stack.pop();
    if (stack.length && node.level > stack[stack.length - 1].level) stack[stack.length - 1].children.push(node);
    else roots.push(node);
    stack.push(node);
  });
  return roots;
}

export function normalizeSources(value: unknown): SourceReference[] {
  const list = unwrapList(value);
  return list.map((item, index) => {
    const row = asRecord(item);
    const rawId = String(row.id ?? '');
    const sourceId = String(row.source_id ?? '');
    const chunkId = String(row.chunk_id ?? row.document_chunk_id ?? row.chunkId ?? (/^S\d+$/i.test(rawId) ? '' : rawId));
    const rawLabel = String(row.label ?? row.source_label ?? row.ref ?? sourceId ?? '');
    const normalizedLabel = rawLabel && /^S\d+$/i.test(rawLabel) ? `[${rawLabel.toUpperCase()}]` : (rawLabel || `[S${index + 1}]`);
    return {
      id: String(row.id ?? chunkId ?? `source-${index + 1}`),
      chunk_id: chunkId,
      label: normalizedLabel,
      page_number: typeof row.page_number === 'number' ? row.page_number : (typeof row.page === 'number' ? row.page : undefined),
      page_start: typeof row.page_start === 'number' ? row.page_start : undefined,
      page_end: typeof row.page_end === 'number' ? row.page_end : undefined,
      chapter_id: typeof row.chapter_id === 'string' ? row.chapter_id : undefined,
      chapter_title: typeof row.chapter_title === 'string' ? row.chapter_title : (typeof row.chapter === 'string' ? row.chapter : undefined),
      text: typeof row.text === 'string' ? row.text : (typeof row.chunk_text === 'string' ? row.chunk_text : undefined),
    };
  }).filter((source) => Boolean(source.chunk_id || source.text));
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...init?.headers,
      },
    });
  } catch {
    throw new Error('Не удалось связаться с FastAPI. Проверь, что backend запущен на http://127.0.0.1:8000.');
  }

  const contentType = response.headers.get('content-type') || '';
  const payload: unknown = contentType.includes('application/json')
    ? await response.json().catch(() => null)
    : await response.text().catch(() => '');

  if (!response.ok) {
    const body = asRecord(payload);
    const detail = body.detail ?? body.message ?? body.error;
    const isLlmEndpoint = path.startsWith('/chat/') || path.startsWith('/summaries/');
    const isLlmUnavailable = isLlmEndpoint && [502, 503, 504].includes(response.status);
    const message = isLlmUnavailable
      ? LLM_UNAVAILABLE_MESSAGE
      : typeof detail === 'string'
        ? detail
        : typeof payload === 'string' && payload.trim()
          ? payload
          : `Ошибка API (${response.status})`;
    const error = new Error(message) as Error & { status?: number; code?: string };
    error.status = response.status;
    if (isLlmUnavailable) error.code = 'LLM_UNAVAILABLE';
    throw error;
  }
  return payload as T;
}

export async function getBooks(): Promise<Book[]> {
  const data = await request<unknown>('/books/');
  return unwrapList(data).map(normalizeBook).filter((book) => book.id);
}

export async function getBook(bookId: string): Promise<Book> {
  return normalizeBook(await request<unknown>(`/books/${encodeURIComponent(bookId)}`));
}

export async function getChapterTree(bookId: string): Promise<Chapter[]> {
  try {
    const tree = await request<unknown>(`/chapters/books/${encodeURIComponent(bookId)}/tree`);
    return unwrapList(tree).map(normalizeChapter);
  } catch (error) {
    const status = (error as Error & { status?: number }).status;
    if (status !== 404 && status !== 405) throw error;
    const flat = await request<unknown>(`/chapters/books/${encodeURIComponent(bookId)}`);
    return buildTreeFromFlat(unwrapList(flat).map(normalizeChapter));
  }
}

export async function uploadBook(file: File): Promise<Book> {
  const form = new FormData();
  form.append('file', file);
  return normalizeBook(await request<unknown>('/books/upload', { method: 'POST', body: form }));
}

export async function deleteBook(bookId: string): Promise<void> {
  await request<unknown>(`/books/${encodeURIComponent(bookId)}`, { method: 'DELETE' });
}

export async function generateSummary(bookId: string, chapterIds: string[]): Promise<unknown> {
  const mode = chapterIds.length ? 'chapters' : 'book';
  return request<unknown>('/summaries/generate', {
    method: 'POST',
    body: JSON.stringify({
      book_id: bookId,
      mode,
      chapter_ids: chapterIds.length ? chapterIds : null,
      query: null,
    }),
  });
}

export async function sendChatMessage(args: {
  bookId: string;
  message: string;
  chapterIds: string[];
  history: { role: 'user' | 'assistant'; content: string }[];
}): Promise<unknown> {
  return request<unknown>('/chat/', {
    method: 'POST',
    body: JSON.stringify({
      book_id: args.bookId,
      message: args.message,
      mode: args.chapterIds.length ? 'chapters' : 'book',
      chapter_ids: args.chapterIds.length ? args.chapterIds : null,
      top_k: 5,
      history: args.history,
    }),
  });
}

export async function getSource(chunkId: string): Promise<unknown> {
  return request<unknown>(`/chat/sources/${encodeURIComponent(chunkId)}`);
}
