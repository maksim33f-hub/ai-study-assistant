# AI Study Assistant — frontend

Готовый frontend для существующего FastAPI backend. Приложение сделано на React + TypeScript + Vite. Вёрстка адаптивная, основной сценарий — библиотека учебников, дерево глав, саммари в центре и сворачиваемый RAG-чат снизу.

## 1. Установка в проект

Скопируй папку `frontend` из архива в корень проекта рядом с `src`, `data` и `tests`:

```text
AI_Study_Assistant/
├── data/
├── frontend/
├── src/
│   └── app/
├── tests/
└── ...
```

Не копируй содержимое frontend внутрь `src/app`: это отдельное приложение.

## 2. Требования

- Node.js (актуальная LTS-версия)
- npm (устанавливается вместе с Node.js)
- Python backend запускается на `http://127.0.0.1:8000`

Проверь версии в терминале PyCharm:

```powershell
node -v
npm -v
```

## 3. Установка зависимостей и запуск

Открой два терминала PyCharm.

Терминал №1 — backend, из корня проекта:

```powershell
uvicorn app.main:app --reload --app-dir src
```

Терминал №2 — frontend:

```powershell
cd frontend
npm install
npm run dev
```

Открой адрес, который напечатает Vite (по умолчанию `http://127.0.0.1:5173`). В `vite.config.ts` уже настроен proxy `/api` на FastAPI `http://127.0.0.1:8000`, поэтому при локальной разработке обычно не требуется менять CORS в FastAPI.

## 4. Подключённые маршруты

| Сценарий | HTTP endpoint |
|---|---|
| Список книг | `GET /api/v1/books/` |
| Карточка книги / обновление статуса | `GET /api/v1/books/{book_id}` |
| Загрузка PDF | `POST /api/v1/books/upload` (multipart field `file`) |
| Удаление книги | `DELETE /api/v1/books/{book_id}` |
| Дерево глав | `GET /api/v1/chapters/books/{book_id}/tree` |
| Совместимость с плоскими главами | `GET /api/v1/chapters/books/{book_id}` |
| Генерация саммари | `POST /api/v1/summaries/` |
| RAG-чат | `POST /api/v1/chat/` |
| Получение текста источника | `GET /api/v1/chat/sources/{chunk_id}` |

Список книг, загрузка, удаление и дерево глав соответствуют backend-контрактам из переданного library patch. Для дерева frontend имеет fallback на плоский endpoint, если `.../tree` вернёт 404/405.

## 5. Контракт саммари и чата

Для генерации саммари frontend отправляет:

```json
{
  "book_id": "...",
  "mode": "book",
  "chapter_ids": null,
  "query": null
}
```

Когда пользователь выбрал главы, `mode` будет `chapters`, а `chapter_ids` — массив их ID.

Для чата frontend отправляет:

```json
{
  "book_id": "...",
  "message": "Вопрос пользователя",
  "mode": "book",
  "chapter_ids": null,
  "top_k": 5,
  "history": []
}
```

Ожидаемые поля ответа чата: `answer` (или `response` / `message` / `content`) и `sources` (или `source_documents` / `references`). Источник может содержать `chunk_id`, `label`, `page_number` или `page_start`, `chapter_title`, `text`. Frontend принимает несколько распространённых названий полей.

**Важно:** сами файлы `schemas/summaries.py`, `schemas/chat.py`, `api/v1/summaries.py` и `api/v1/chat.py` в этой задаче не были переданы. Поэтому точные тела запросов и ответов для этих двух маршрутов необходимо один раз сверить с `http://127.0.0.1:8000/docs`. Если названия полей отличаются, достаточно поправить `generateSummary()` и `sendChatMessage()` в `src/api/client.ts`, а извлечение текста/источников — в `src/utils/content.tsx` и `src/App.tsx`.

## 6. Если backend работает не на localhost:8000

Локальный адрес API задаётся через `.env`:

```env
VITE_API_BASE_URL=/api/v1
```

Для другого сервера укажи абсолютный адрес, например:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

Если frontend и backend раздаются с разных origin, добавь origin frontend в CORS middleware FastAPI. Для Vite dev server это `http://127.0.0.1:5173` и/или `http://localhost:5173`.

## 7. Сборка для production

```powershell
npm run build
```

Готовая статика появится в `frontend/dist`. Для production нужно настроить веб-сервер так, чтобы frontend раздавался как SPA, а `/api` проксировался на FastAPI.
