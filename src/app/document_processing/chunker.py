from dataclasses import dataclass

from app.vector_store.embedding_service import get_embedding_model


DEFAULT_CHUNK_SIZE_TOKENS = 440
DEFAULT_OVERLAP_TOKENS = 40


@dataclass
class TextChunk:
    text: str
    page_number: int
    # Индекс узла структуры в списке ChapterCandidate.
    # Это может быть часть, глава или вложенная тема.
    chapter_index: int | None = None
    # Позиции относительно исходного текста PDF-страницы.
    start_char: int | None = None
    end_char: int | None = None


def _find_chunk_end(text, offsets, start_token, end_token):
    """Ищет удобную границу предложения или слова."""

    min_end = start_token + max(
        1,
        (end_token - start_token) // 2
    )

    best_space_break = None

    for candidate in range(end_token, min_end, -1):
        previous_end = offsets[candidate - 1][1]
        next_start = offsets[candidate][0]
        gap = text[previous_end:next_start]

        if gap and gap.isspace():
            previous_text = text[:previous_end].rstrip()

            if previous_text.endswith((".", "!", "?", ";", ":")):
                return candidate

            if best_space_break is None:
                best_space_break = candidate

    return best_space_break or end_token


def _split_text_with_offsets(
    text,
    base_offset=0,
    chunk_size=DEFAULT_CHUNK_SIZE_TOKENS,
    overlap=DEFAULT_OVERLAP_TOKENS,
    tokenizer=None,
    max_seq_length=512,
    prefix="passage: "
):
    """Делит текст и возвращает (текст чанка, начало, конец)."""

    if not text or not text.strip():
        return []

    if chunk_size <= 0:
        raise ValueError("chunk_size должен быть положительным")

    if tokenizer is None:
        model = get_embedding_model()
        tokenizer = model.tokenizer
        max_seq_length = model.max_seq_length

    if not getattr(tokenizer, "is_fast", False):
        raise RuntimeError(
            "Для разбиения текста требуется Fast Tokenizer "
            "с поддержкой offset_mapping."
        )

    leading_chars = len(text) - len(text.lstrip())
    trimmed_text = text.strip()
    base_offset += leading_chars

    prefix_tokens = len(
        tokenizer(
            prefix,
            add_special_tokens=True,
            truncation=False
        )["input_ids"]
    )

    safe_limit = max_seq_length - prefix_tokens - 8
    effective_chunk_size = min(chunk_size, safe_limit)

    if effective_chunk_size <= 0:
        raise ValueError("Недостаточный лимит токенов модели")

    if overlap < 0 or overlap >= effective_chunk_size:
        raise ValueError("Некорректный overlap")

    encoded = tokenizer(
        trimmed_text,
        add_special_tokens=False,
        return_offsets_mapping=True,
        truncation=False,
        padding=False
    )

    offsets = [
        (int(start), int(end))
        for start, end in encoded["offset_mapping"]
        if end > start
    ]

    if not offsets:
        return []

    chunks = []
    start_token = 0
    total_tokens = len(offsets)

    while start_token < total_tokens:
        end_token = min(
            start_token + effective_chunk_size,
            total_tokens
        )

        if end_token < total_tokens:
            end_token = _find_chunk_end(
                trimmed_text,
                offsets,
                start_token,
                end_token
            )

        start_char = offsets[start_token][0]
        end_char = offsets[end_token - 1][1]
        raw_chunk = trimmed_text[start_char:end_char]
        left_trim = len(raw_chunk) - len(raw_chunk.lstrip())
        chunk = raw_chunk.strip()

        if chunk:
            chunk_start = base_offset + start_char + left_trim
            chunk_end = chunk_start + len(chunk)
            chunks.append((chunk, chunk_start, chunk_end))

        if end_token >= total_tokens:
            break

        start_token = max(
            end_token - overlap,
            start_token + 1
        )

    return chunks


def split_text(
    text,
    chunk_size=DEFAULT_CHUNK_SIZE_TOKENS,
    overlap=DEFAULT_OVERLAP_TOKENS,
    tokenizer=None,
    max_seq_length=512,
    prefix="passage: "
):
    """Совместимый интерфейс: возвращает только тексты чанков."""

    return [
        item[0]
        for item in _split_text_with_offsets(
            text,
            chunk_size=chunk_size,
            overlap=overlap,
            tokenizer=tokenizer,
            max_seq_length=max_seq_length,
            prefix=prefix,
        )
    ]


def _is_ancestor(ancestor_index, child_index, candidates):
    current_index = candidates[child_index].parent_index
    visited = set()

    while current_index is not None and current_index not in visited:
        if current_index == ancestor_index:
            return True
        visited.add(current_index)
        current_index = candidates[current_index].parent_index

    return False


def _active_chapter_index(chapter_candidates, page_number, char_offset):
    """Возвращает наиболее глубокий узел, действующий в этой позиции.

    Если точное положение заголовка неизвестно, но на странице начинается
    только один узел структуры, вся страница относится к нему. Если на одной
    странице начинаются несколько соседних узлов и их порядок нельзя
    восстановить по тексту, оставляем её у общего родителя или без главы.
    """

    active_index = None
    unknown_on_page = []

    for index, candidate in enumerate(chapter_candidates):
        candidate_page = candidate.start_page
        candidate_offset = candidate.start_offset

        if candidate_page < page_number:
            active_index = index
        elif candidate_page == page_number:
            if candidate_offset is None:
                unknown_on_page.append(index)
            elif candidate_offset <= char_offset:
                active_index = index
        elif candidate_page > page_number:
            break

    if unknown_on_page:
        # Один узел с неизвестным offset: по номеру страницы известно,
        # что он начинается здесь. Относим страницу к нему целиком.
        if len(unknown_on_page) == 1:
            return unknown_on_page[0]

        # Несколько неизвестных узлов на одной странице. Если они образуют
        # цепочку родитель -> потомок, выбираем самый глубокий.
        chain = all(
            _is_ancestor(unknown_on_page[index], unknown_on_page[index + 1], chapter_candidates)
            for index in range(len(unknown_on_page) - 1)
        )
        if chain:
            return unknown_on_page[-1]

        # Несколько соседних тем начинаются на одной странице, но точные
        # позиции не найдены: не выбираем одну из них наугад. Если текущий
        # узел является их общим предком, оставляем страницу у него.
        if active_index is not None and all(
            _is_ancestor(active_index, unknown_index, chapter_candidates)
            for unknown_index in unknown_on_page
        ):
            return active_index

        return None

    return active_index


def chunk_pages(
    pages,
    chunk_size=DEFAULT_CHUNK_SIZE_TOKENS,
    overlap=DEFAULT_OVERLAP_TOKENS,
    chapter_candidates=None
):
    """Разбивает PDF на чанки, не пересекая найденные границы разделов."""

    pages = list(pages)
    chapter_candidates = list(chapter_candidates or [])

    if not pages:
        return []

    model = get_embedding_model()
    tokenizer = model.tokenizer
    result = []

    for page in pages:
        page_text = page.text
        if not page_text.strip():
            continue

        boundaries = {0, len(page_text)}

        for candidate in chapter_candidates:
            if candidate.start_page != page.page_number:
                continue

            offset = candidate.start_offset
            if offset is not None and 0 < offset < len(page_text):
                boundaries.add(offset)

        ordered_boundaries = sorted(boundaries)

        for segment_start, segment_end in zip(
            ordered_boundaries,
            ordered_boundaries[1:]
        ):
            segment = page_text[segment_start:segment_end]
            if not segment.strip():
                continue

            chapter_index = _active_chapter_index(
                chapter_candidates,
                page.page_number,
                segment_start
            )

            segment_chunks = _split_text_with_offsets(
                segment,
                base_offset=segment_start,
                chunk_size=chunk_size,
                overlap=overlap,
                tokenizer=tokenizer,
                max_seq_length=model.max_seq_length
            )

            for chunk_text, start_char, end_char in segment_chunks:
                result.append(
                    TextChunk(
                        text=chunk_text,
                        page_number=page.page_number,
                        chapter_index=chapter_index,
                        start_char=start_char,
                        end_char=end_char
                    )
                )

    return result
