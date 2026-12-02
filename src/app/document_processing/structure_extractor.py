from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
import re


@dataclass
class ChapterCandidate:
    """Один узел структуры книги: часть, глава, тема или подраздел."""

    title: str
    level: int
    start_page: int
    end_page: int
    source: str
    start_offset: int | None = 0
    parent_index: int | None = None
    sort_order: int = 0
    printed_page: int | None = None


# Поддерживаются в том числе разреженные PDF-тексты вида «Г л а в а 1».
CHAPTER_PREFIX_RE = re.compile(
    r"^Г\s*л\s*а\s*в\s*а\s*(?:№\s*)?([0-9]+|[IVXLCDM]+)\s*[.:—–-]?\s*(.*)$",
    re.IGNORECASE,
)

SHORT_CHAPTER_PREFIX_RE = re.compile(
    r"^(?:Гл\.?|Глава)\s*(?:№\s*)?([0-9]+|[IVXLCDM]+)\s*[.:—–-]?\s*(.*)$",
    re.IGNORECASE,
)

ENGLISH_CHAPTER_PREFIX_RE = re.compile(
    r"^CHAPTER\s+(?:NO\.?\s*)?([0-9]+|[IVXLCDM]+)\s*[.:—–-]?\s*(.*)$",
    re.IGNORECASE,
)

SECTION_PREFIX_RE = re.compile(
    r"^(?:§|ПАРАГРАФ)\s*(\d+(?:\.\d+)*)\s*[.:)—–-]?\s*(.+)$",
    re.IGNORECASE,
)

PART_PREFIX_RE = re.compile(
    r"^([IVXLCDM]+)\s*[.)]\s*(.+)$",
    re.IGNORECASE,
)

PART_WORD_RE = re.compile(
    r"^(?:ЧАСТЬ|PART)\s+([IVXLCDM]+|\d+)\s*[.:—–-]?\s*(.+)$",
    re.IGNORECASE,
)

LEADER_ONLY_PAGE_RE = re.compile(
    r"^(?:(?:\.\s*){3,}|…+)\s*(\d{1,4})\s*$"
)

# Строка оглавления с точечным лидером и номером печатной страницы.
# Поддерживает и «........ 17», и «. . . . . 17».
DOTTED_PAGE_RE = re.compile(
    r"^(?P<title>.*?\S)\s*(?P<leader>(?:\.\s*){3,}|…{1,})\s*(?P<page>\d{1,4})\s*$"
)

# Заголовки частей/глав в оглавлении иногда выводятся без точечного лидера.
TRAILING_PAGE_RE = re.compile(r"^(?P<title>.+?)\s+(?P<page>\d{1,4})\s*$")

SPACED_CHAPTER_WORD_RE = re.compile(r"г\s*л\s*а\s*в\s*а", re.IGNORECASE)
GRADE_SUFFIX_RE = re.compile(r"\s*\(\s*\d{1,2}\s*[–—-]\s*\d{1,2}\s*\)\s*$")
AUTHOR_SUFFIX_RE = re.compile(
    r"(?:\s+[А-ЯЁA-Z]\.\s*){1,3}[А-ЯЁA-Z][а-яёa-z-]+\.?\s*$"
)


def _normalize_title_for_match(value: str) -> str:
    value = value.casefold().replace("ё", "е")
    value = re.sub(r"([а-яa-z])[-–—]\s+([а-яa-z])", r"\1\2", value)
    return " ".join(re.findall(r"[0-9a-zа-я]+", value))


def _clean_entry_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip(" .\t\u00a0")
    title = GRADE_SUFFIX_RE.sub("", title).strip()
    title = AUTHOR_SUFFIX_RE.sub("", title).strip(" .")
    return title


def _parse_toc_row(raw_line: str):
    """Возвращает (title, printed_page, kind, indent) для строки оглавления."""

    line = raw_line.rstrip("\r\n\t")
    indent = len(line) - len(line.lstrip(" "))
    stripped = line.strip()
    if not stripped:
        return None

    match = DOTTED_PAGE_RE.match(stripped)
    has_leader = match is not None

    if match:
        title = match.group("title")
        page = int(match.group("page"))
    else:
        match = TRAILING_PAGE_RE.match(stripped)
        if not match:
            return None
        title = match.group("title")
        page = int(match.group("page"))

    title = re.sub(r"\s+", " ", title).strip(" .\t\u00a0")
    if not title:
        return None

    chapter_match = CHAPTER_PREFIX_RE.match(title)
    if chapter_match is None:
        chapter_match = SHORT_CHAPTER_PREFIX_RE.match(title)
    if chapter_match is None:
        chapter_match = ENGLISH_CHAPTER_PREFIX_RE.match(title)

    if chapter_match:
        chapter_number, chapter_title = chapter_match.groups()
        chapter_title = _clean_entry_title(chapter_title)
        return {
            "title": chapter_title or f"Глава {chapter_number}",
            "printed_page": page,
            "kind": "chapter",
            "number": chapter_number,
            "indent": indent,
            "has_leader": has_leader,
        }

    part_match = PART_PREFIX_RE.match(title)
    if part_match is None:
        part_match = PART_WORD_RE.match(title)
    if part_match:
        part_number, part_title = part_match.groups()
        return {
            "title": _clean_entry_title(part_title),
            "printed_page": page,
            "kind": "part",
            "number": part_number,
            "indent": indent,
            "has_leader": has_leader,
        }

    # Общие строки с конечным номером страницы становятся кандидатами
    # в темы. Они будут включены только тогда, когда вся страница
    # подтверждена как оглавление (плотность записей/явные маркеры).
    return {
        "title": _clean_entry_title(title),
        "printed_page": page,
        "kind": "topic",
        "number": None,
        "indent": indent,
        "has_leader": has_leader,
    }


def _collect_printed_toc_rows(pages, max_scan_pages: int = 80):
    """Находит страницы печатного оглавления в начале PDF."""

    parsed_by_page: dict[int, list[dict]] = {}
    scan_pages = list(pages[:max_scan_pages])

    for page in scan_pages:
        lines = page.text.splitlines()
        pending: list[str] = []
        rows: list[dict] = []

        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped:
                continue

            if stripped.casefold().replace("ё", "е") in {
                "содержание", "оглавление", "contents", "table of contents"
            }:
                continue

            parsed = _parse_toc_row(raw_line)

            # В некоторых PDF точечный лидер и номер страницы извлекаются
            # отдельной строкой. Соединяем её с накопленным названием.
            leader_only = LEADER_ONLY_PAGE_RE.match(stripped)
            if parsed is None and leader_only and pending:
                prefix = " ".join(part.strip() for part in pending if part.strip())
                parsed = _parse_toc_row(
                    f"{prefix} . . . {leader_only.group(1)}"
                )
                pending.clear()

            if parsed is not None:
                # Название пункта оглавления иногда переносится на строку
                # перед точечным лидером.
                if pending:
                    prefix = " ".join(part.strip() for part in pending if part.strip())
                    if prefix:
                        parsed["title"] = _clean_entry_title(
                            f"{prefix} {parsed['title']}"
                        )
                    pending.clear()
                rows.append(parsed)
            elif len(stripped) <= 180:
                # Храним возможный перенос названия. Обычные строки текста
                # не станут строками оглавления без номера страницы/лидера.
                pending.append(stripped)
                if len(pending) > 3:
                    pending = pending[-3:]

        if rows:
            parsed_by_page[page.page_number] = rows

    # Страница считается страницей оглавления, если на ней есть несколько
    # структурных строк или заголовок «Содержание» и хотя бы одна строка.
    toc_page_numbers = set()
    for page in scan_pages:
        rows = parsed_by_page.get(page.page_number, [])
        if len(rows) < 2:
            continue
        explicit_rows = sum(row["kind"] in {"part", "chapter"} for row in rows)
        dotted_rows = sum(row["has_leader"] for row in rows)
        page_text = page.text.casefold().replace("ё", "е")
        has_contents_label = any(
            word in page_text for word in ("содержание", "оглавление", "contents")
        )
        if (
            has_contents_label
            or (explicit_rows >= 1 and (len(rows) >= 3 or dotted_rows >= 1))
            or dotted_rows >= 3
        ):
            toc_page_numbers.add(page.page_number)

    # Оглавление может продолжаться на следующей странице, где остались
    # только строки с точечными лидерами.
    for page_number, rows in parsed_by_page.items():
        if len(rows) >= 3 and sum(row["has_leader"] for row in rows) >= 2:
            toc_page_numbers.add(page_number)

    all_rows = []
    for page_number in sorted(toc_page_numbers):
        all_rows.extend(parsed_by_page.get(page_number, []))

    return all_rows, toc_page_numbers


def _build_body_heading_index(
    pages,
    excluded_pages: set[int] | None = None,
    allowed_pages: set[int] | None = None,
):
    """Однократно индексирует первые строки страниц для быстрого поиска заголовков.

    Раньше для каждой строки оглавления заново перебирались все страницы,
    повторно разбивались на строки и нормализовались. Здесь подготовка делается
    один раз, а поиск конкретного названия использует обратный индекс слов.
    """

    excluded_pages = set(excluded_pages or ())
    windows = []
    token_to_windows: dict[str, list[int]] = {}

    for page in pages:
        if page.page_number in excluded_pages:
            continue
        if allowed_pages is not None and page.page_number not in allowed_pages:
            continue

        visible_lines = []
        char_offset = 0
        for raw_line in page.text.splitlines(keepends=True)[:35]:
            line = raw_line.strip()
            if line:
                visible_lines.append((char_offset, line))
            char_offset += len(raw_line)

        # Сохраняем те же окна из 1, 2 и 3 строк, что использовались раньше.
        for start_index in range(len(visible_lines)):
            for width in (1, 2, 3):
                window = visible_lines[start_index:start_index + width]
                if not window:
                    continue

                candidate_text = " ".join(item[1] for item in window)
                normalized = _normalize_title_for_match(candidate_text)
                if not normalized:
                    continue

                tokens = set(normalized.split())
                window_index = len(windows)
                single_lines = tuple(
                    (line_offset, _normalize_title_for_match(line))
                    for line_offset, line in window
                )
                windows.append((
                    page.page_number,
                    window[0][0],
                    normalized,
                    single_lines,
                    tokens,
                ))

                for token in tokens:
                    # Короткие служебные слова почти не помогают поиску,
                    # но создают очень длинные списки совпадений.
                    if len(token) >= 3:
                        token_to_windows.setdefault(token, []).append(window_index)

    return {
        "windows": windows,
        "token_to_windows": token_to_windows,
    }


def _find_body_heading(
    pages,
    title: str,
    excluded_pages: set[int],
    allowed_pages: set[int] | None = None,
    heading_index=None,
):
    """Ищет заголовок по заранее подготовленному индексу страниц."""

    query = _normalize_title_for_match(title)
    query_tokens = list(dict.fromkeys(token for token in query.split() if len(token) >= 3))
    if len(query.split()) < 2 or not query_tokens:
        return None

    if heading_index is None:
        heading_index = _build_body_heading_index(
            pages,
            excluded_pages=excluded_pages,
            allowed_pages=allowed_pages,
        )

    windows = heading_index["windows"]
    token_to_windows = heading_index["token_to_windows"]

    # Берём окна, содержащие наиболее редкие значимые слова запроса.
    # Это сохраняет поиск по отдельным словам, но не запускает SequenceMatcher
    # на десятках тысяч заведомо нерелевантных окон.
    postings = [
        token_to_windows[token]
        for token in query_tokens
        if token in token_to_windows
    ]
    if not postings:
        return None

    postings.sort(key=len)
    candidate_indices = set()
    for posting in postings[:4]:
        candidate_indices.update(posting)

    if allowed_pages is not None:
        candidate_indices = {
            index for index in candidate_indices
            if windows[index][0] in allowed_pages
        }

    if not candidate_indices:
        return None

    # Индексы добавлялись в порядке страниц и строк; сортировка сохраняет
    # прежнее правило выбора самого раннего точного совпадения.
    ordered_indices = sorted(candidate_indices)

    # Точный поиск выполняем отдельно. При score=1 никакое нечёткое совпадение
    # не может быть лучше, поэтому можно сразу вернуть первое совпадение.
    for index in ordered_indices:
        page_number, offset, normalized, single_lines, _ = windows[index]
        if query in normalized:
            match_offset = offset
            for line_offset, single_normalized in single_lines:
                if query in single_normalized:
                    match_offset = line_offset
                    break
            return page_number, match_offset

    best = None
    for index in ordered_indices:
        page_number, offset, normalized, _single_lines, candidate_tokens = windows[index]
        coverage = sum(token in candidate_tokens for token in query.split()) / len(query.split())
        matcher = SequenceMatcher(None, query, normalized)
        # quick_ratio() — верхняя оценка ratio(); если даже она ниже порога,
        # полноценное сравнение строк не требуется.
        quick_score = matcher.quick_ratio()
        if max(coverage * 0.9, quick_score) < 0.72:
            continue
        sequence_score = matcher.ratio()
        score = max(coverage * 0.9, sequence_score)

        if best is None or score > best[0]:
            best = (score, page_number, offset)

    if best is None or best[0] < 0.72:
        return None

    return best[1], best[2]


def _build_candidates_from_printed_toc(pdf_document):
    rows, toc_pages = _collect_printed_toc_rows(pdf_document.pages)
    if len(rows) < 2:
        return []

    # Первая фаза: сначала используем явные заголовки в основном тексте
    # (например, «Гл. 1») как опорные точки. Это защищает от ложного совпадения
    # с названием книги на обложке или в предисловии.
    anchors = {}
    offsets = Counter()
    explicit_candidates = extract_from_headings(
        pdf_document.pages,
        pdf_document.page_count,
        excluded_pages=toc_pages
    )
    if pdf_document.toc:
        explicit_candidates.extend(
            extract_from_bookmarks(
                pdf_document.toc,
                pdf_document.pages,
                pdf_document.page_count
            )
        )

    for row_index, row in enumerate(rows):
        row_title = _normalize_title_for_match(row["title"])
        best_heading = None

        for heading in explicit_candidates:
            heading_title = _normalize_title_for_match(heading.title)
            if not row_title or not heading_title:
                continue
            if row_title in heading_title or heading_title in row_title:
                score = 1.0
            else:
                score = SequenceMatcher(None, row_title, heading_title).ratio()

            if best_heading is None or score > best_heading[0]:
                best_heading = (score, heading)

            # Точное совпадение уже имеет максимально возможную оценку.
            # Продолжать сравнение с остальными заголовками незачем.
            if score == 1.0:
                break

        if best_heading is not None and best_heading[0] >= 0.72:
            heading = best_heading[1]
            anchors[row_index] = (
                heading.start_page,
                heading.start_offset if heading.start_offset is not None else 0
            )
            offsets[heading.start_page - row["printed_page"]] += 1

    stable_offset = None
    if offsets:
        offset, count = offsets.most_common(1)[0]
        if count >= 2 and count / sum(offsets.values()) >= 0.6:
            stable_offset = offset

    # Вторая фаза: ищем названия тем в основном тексте.
    # ВАЖНО: индекс первых строк страниц строится один раз, а не заново
    # для каждой темы оглавления. При известном смещении индекс ограничивается
    # окрестностями ожидаемых страниц.
    rows_to_search = [
        row_index for row_index in range(len(rows))
        if row_index not in anchors
    ]

    search_pages = None
    if stable_offset is not None:
        search_pages = set()
        for row_index in rows_to_search:
            expected_page = rows[row_index]["printed_page"] + stable_offset
            search_pages.update(
                page_number
                for page_number in range(expected_page - 1, expected_page + 2)
                if 1 <= page_number <= pdf_document.page_count
            )

    if rows_to_search:
        heading_index = _build_body_heading_index(
            pdf_document.pages,
            excluded_pages=toc_pages,
            allowed_pages=search_pages,
        )

        for row_index in rows_to_search:
            row = rows[row_index]

            allowed_pages = None
            if stable_offset is not None:
                expected_page = row["printed_page"] + stable_offset
                allowed_pages = {
                    page_number
                    for page_number in range(expected_page - 1, expected_page + 2)
                    if 1 <= page_number <= pdf_document.page_count
                }

            body_match = _find_body_heading(
                pdf_document.pages,
                row["title"],
                toc_pages,
                allowed_pages=allowed_pages,
                heading_index=heading_index,
            )
            if body_match is not None:
                physical_page, char_offset = body_match
                anchors[row_index] = (physical_page, char_offset)
                offsets[physical_page - row["printed_page"]] += 1

    if stable_offset is None and offsets:
        offset, count = offsets.most_common(1)[0]
        if count >= 2 and count / sum(offsets.values()) >= 0.6:
            stable_offset = offset

    # Восстанавливаем иерархию по явным маркерам и порядку в оглавлении.
    candidates: list[ChapterCandidate] = []
    current_part_index = None
    current_chapter_index = None
    previous_topic_indent = None
    topic_stack: list[tuple[int, int]] = []

    for row_index, row in enumerate(rows):
        kind = row["kind"]
        parent_index = None

        if row_index in anchors:
            start_page, start_offset = anchors[row_index]
        elif stable_offset is not None:
            start_page = row["printed_page"] + stable_offset
            # Номер страницы известен, но точный offset заголовка — нет.
            start_offset = None
        else:
            # Не назначаем неподтверждённую печатную страницу как физическую.
            # Сбрасываем контекст пропущенного узла, чтобы его потомки
            # не прикрепились случайно к предыдущей главе/части.
            if row["kind"] == "part":
                current_part_index = None
                current_chapter_index = None
                topic_stack.clear()
                previous_topic_indent = None
            elif row["kind"] == "chapter":
                current_chapter_index = None
                topic_stack.clear()
                previous_topic_indent = None
            else:
                topic_stack.clear()
                previous_topic_indent = None
            continue

        if not 1 <= start_page <= pdf_document.page_count:
            if row["kind"] == "part":
                current_part_index = None
                current_chapter_index = None
                topic_stack.clear()
                previous_topic_indent = None
            elif row["kind"] == "chapter":
                current_chapter_index = None
                topic_stack.clear()
                previous_topic_indent = None
            else:
                topic_stack.clear()
                previous_topic_indent = None
            continue

        if kind == "part":
            level = 1
        elif kind == "chapter":
            if current_part_index is not None:
                parent_index = current_part_index
                level = 2
            else:
                level = 1
        else:
            if current_chapter_index is not None:
                parent_index = current_chapter_index
                level = candidates[current_chapter_index].level + 1
            elif current_part_index is not None:
                parent_index = current_part_index
                level = candidates[current_part_index].level + 1
            else:
                level = 1

            # Вложенность тем восстанавливаем по отступам оглавления.
            # Соседние строки с одинаковым отступом становятся соседями.
            indent = row["indent"]
            while topic_stack and topic_stack[-1][0] >= indent:
                topic_stack.pop()
            if topic_stack:
                parent_index = topic_stack[-1][1]
                level = candidates[parent_index].level + 1

        candidate_index = len(candidates)
        candidates.append(
            ChapterCandidate(
                title=row["title"],
                level=level,
                start_page=start_page,
                end_page=pdf_document.page_count,
                source="printed_toc",
                start_offset=start_offset,
                parent_index=parent_index,
                sort_order=candidate_index,
                printed_page=row["printed_page"],
            )
        )

        if kind == "part":
            current_part_index = candidate_index
            current_chapter_index = None
            topic_stack.clear()
            previous_topic_indent = None
        elif kind == "chapter":
            current_chapter_index = candidate_index
            topic_stack.clear()
            previous_topic_indent = None
        else:
            topic_stack.append((row["indent"], candidate_index))
            previous_topic_indent = row["indent"]

    if len(candidates) < 2:
        return []

    return _sort_and_calculate_ranges(candidates, pdf_document.page_count)


def _sort_and_calculate_ranges(candidates, page_count: int):
    """Сортирует узлы и вычисляет границы по соседям того же/верхнего уровня."""

    old_to_new = {}
    indexed = list(enumerate(candidates))

    def sort_key(pair):
        candidate = pair[1]
        offset = candidate.start_offset
        if offset is None and candidate.parent_index is not None:
            parent = candidates[candidate.parent_index]
            offset = parent.start_offset
        if offset is None:
            offset = 0
        return (
            candidate.start_page,
            offset,
            candidate.level,
            candidate.sort_order,
        )

    indexed.sort(key=sort_key)

    sorted_candidates = [candidate for _, candidate in indexed]
    for new_index, (old_index, _) in enumerate(indexed):
        old_to_new[old_index] = new_index

    for candidate in sorted_candidates:
        if candidate.parent_index is not None:
            candidate.parent_index = old_to_new.get(candidate.parent_index)

    # Важно: parent_index должен ссылаться на элемент раньше ребёнка.
    # В сложных/неполных оглавлениях порядок уровня может нарушаться;
    # в таком случае снимаем некорректную связь, а не создаём цикл.
    for index, candidate in enumerate(sorted_candidates):
        if candidate.parent_index is not None and candidate.parent_index >= index:
            candidate.parent_index = None

    # Для каждого узла находим ближайший следующий узел того же или
    # более высокого уровня за O(n), вместо вложенного перебора O(n^2).
    next_boundary_pages = [None] * len(sorted_candidates)
    boundary_stack = []

    for index in range(len(sorted_candidates) - 1, -1, -1):
        current_level = sorted_candidates[index].level
        while (
            boundary_stack
            and sorted_candidates[boundary_stack[-1]].level > current_level
        ):
            boundary_stack.pop()

        if boundary_stack:
            next_boundary_pages[index] = sorted_candidates[boundary_stack[-1]].start_page

        boundary_stack.append(index)

    result = []
    for index, candidate in enumerate(sorted_candidates):
        next_boundary = next_boundary_pages[index]

        if next_boundary is not None:
            end_page = max(candidate.start_page, next_boundary - 1)
        elif candidate.parent_index is not None:
            # Конец ребёнка не может выходить за диапазон родителя.
            parent_candidate = sorted_candidates[candidate.parent_index]
            end_page = parent_candidate.end_page
        else:
            end_page = page_count

        result.append(
            ChapterCandidate(
                title=candidate.title,
                level=candidate.level,
                start_page=candidate.start_page,
                end_page=min(page_count, max(candidate.start_page, end_page)),
                source=candidate.source,
                start_offset=candidate.start_offset,
                parent_index=candidate.parent_index,
                sort_order=index,
                printed_page=candidate.printed_page,
            )
        )

    # Повторный проход: для узлов без следующей границы наследуем уже
    # рассчитанный конец родителя.
    for index, candidate in enumerate(result):
        if candidate.parent_index is not None:
            parent_end = result[candidate.parent_index].end_page
            if candidate.end_page > parent_end:
                candidate.end_page = parent_end

    return result


def extract_from_bookmarks(toc, pages, page_count):
    """Извлекает дерево из встроенных PDF-закладок."""

    if not toc:
        return []

    page_texts = {page.page_number: page.text for page in pages}
    candidates = []
    stack: list[tuple[int, int]] = []
    search_positions = {}

    for item in toc:
        level, title, page_number = item[:3]
        title = (title or "").strip()
        page_number = int(page_number)

        if not title or not 1 <= page_number <= page_count:
            continue

        page_text = page_texts.get(page_number, "")
        start_at = search_positions.get(page_number, 0)
        start_offset = _find_title_offset(page_text, title, start_at)
        if start_offset is None:
            start_offset = _find_title_offset(page_text, title, 0)
        if start_offset is not None:
            search_positions[page_number] = start_offset + 1

        while stack and stack[-1][0] >= int(level):
            stack.pop()
        parent_index = stack[-1][1] if stack else None

        candidate_index = len(candidates)
        candidates.append(
            ChapterCandidate(
                title=title,
                level=int(level),
                start_page=page_number,
                end_page=page_count,
                source="bookmarks",
                start_offset=start_offset,
                parent_index=parent_index,
                sort_order=candidate_index,
            )
        )
        stack.append((int(level), candidate_index))

    if not candidates:
        return []

    return _sort_and_calculate_ranges(candidates, page_count)


def _find_title_offset(page_text: str, title: str, start_at: int = 0):
    title = title.strip()
    if not page_text or not title:
        return None

    words = title.split()
    if not words:
        return None

    pattern = r"\s+".join(re.escape(word) for word in words)
    match = re.search(pattern, page_text[start_at:], flags=re.IGNORECASE)
    return start_at + match.start() if match else None


def extract_from_headings(pages, page_count, excluded_pages=None):
    """Консервативный fallback: только явные обозначения главы/параграфа."""

    excluded_pages = set(excluded_pages or [])
    candidates = []
    current_chapter_index = None
    seen_sections = set()
    last_chapter_key = None

    for page in pages:
        if page.page_number in excluded_pages:
            continue
        char_offset = 0
        for raw_line in page.text.splitlines(keepends=True):
            line = raw_line.strip()
            line_offset = char_offset + (len(raw_line) - len(raw_line.lstrip()))
            if not line or len(line) > 200:
                char_offset += len(raw_line)
                continue

            chapter_match = CHAPTER_PREFIX_RE.match(line)
            if chapter_match is None:
                chapter_match = SHORT_CHAPTER_PREFIX_RE.match(line)
            if chapter_match is None:
                chapter_match = ENGLISH_CHAPTER_PREFIX_RE.match(line)

            if chapter_match:
                number, title = chapter_match.groups()
                key = (
                    number.casefold(),
                    _normalize_title_for_match(title)
                )
                if key != last_chapter_key:
                    current_chapter_index = len(candidates)
                    candidates.append(
                        ChapterCandidate(
                            title=_clean_entry_title(title) or f"Глава {number}",
                            level=1,
                            start_page=page.page_number,
                            end_page=page_count,
                            source="heuristic",
                            start_offset=line_offset,
                            parent_index=None,
                            sort_order=len(candidates),
                        )
                    )
                    last_chapter_key = key

            else:
                section_match = SECTION_PREFIX_RE.match(line)
                if section_match:
                    number, title = section_match.groups()
                    key = (current_chapter_index, number.casefold())
                    if key not in seen_sections:
                        candidates.append(
                            ChapterCandidate(
                                title=f"§ {number}. {_clean_entry_title(title)}",
                                level=2 if current_chapter_index is not None else 1,
                                start_page=page.page_number,
                                end_page=page_count,
                                source="heuristic",
                                start_offset=line_offset,
                                parent_index=current_chapter_index,
                                sort_order=len(candidates),
                            )
                        )
                        seen_sections.add(key)

            char_offset += len(raw_line)

    if not candidates:
        return []

    return _sort_and_calculate_ranges(candidates, page_count)


def extract_structure(pdf_document):
    """Выбирает наиболее информативный доступный источник структуры.

    Приоритет:
    1. Печатное оглавление — обычно содержит темы/подразделы.
    2. PDF-закладки — если в них больше структуры.
    3. Явные заголовки в основном тексте.

    Произвольные строки «1.1. Докажите...» намеренно не считаются главами.
    """

    printed_toc = _build_candidates_from_printed_toc(pdf_document)
    bookmarks = extract_from_bookmarks(
        pdf_document.toc,
        pdf_document.pages,
        pdf_document.page_count,
    )

    if printed_toc and (not bookmarks or len(printed_toc) >= len(bookmarks)):
        return printed_toc

    if bookmarks:
        return bookmarks

    # Если печатное оглавление обнаружено, его строки нельзя повторно
    # принимать за заголовки основного текста в fallback-режиме.
    _, toc_page_numbers = _collect_printed_toc_rows(pdf_document.pages)
    return extract_from_headings(
        pdf_document.pages,
        pdf_document.page_count,
        excluded_pages=toc_page_numbers,
    )
