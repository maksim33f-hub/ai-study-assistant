"""Синхронизация фоновой обработки и удаления книги внутри одного процесса."""

from threading import Lock

_locks_guard = Lock()
_book_locks: dict[str, Lock] = {}


def get_book_operation_lock(book_id: str) -> Lock:
    """Возвращает общий lock для всех операций с конкретной книгой."""
    normalized_id = str(book_id).strip()
    if not normalized_id:
        raise ValueError("Необходимо указать book_id")

    with _locks_guard:
        lock = _book_locks.get(normalized_id)
        if lock is None:
            lock = Lock()
            _book_locks[normalized_id] = lock
        return lock
