from sqlalchemy.orm import Session

from app.models.chapter import Chapter


class ChapterRepository:

    @staticmethod
    def create_many(db: Session, chapters: list[Chapter]):
        db.add_all(chapters)
        db.flush()
        return chapters

    @staticmethod
    def get_by_book(db: Session, book_id: str):
        return db.query(Chapter).filter(
            Chapter.book_id == book_id
        ).order_by(
            Chapter.start_page,
            Chapter.sort_order,
            Chapter.level
        ).all()


    @staticmethod
    def get_tree(db: Session, book_id: str) -> list[dict]:
        """Возвращает структуру книги как вложенное дерево словарей."""

        chapters = ChapterRepository.get_by_book(db, book_id)
        nodes = {
            chapter.id: {
                "id": chapter.id,
                "book_id": chapter.book_id,
                "parent_id": chapter.parent_id,
                "title": chapter.title,
                "level": chapter.level,
                "start_page": chapter.start_page,
                "end_page": chapter.end_page,
                "source": chapter.source,
                "sort_order": chapter.sort_order,
                "children": [],
            }
            for chapter in chapters
        }

        roots = []
        for chapter in chapters:
            node = nodes[chapter.id]
            if chapter.parent_id and chapter.parent_id in nodes:
                nodes[chapter.parent_id]["children"].append(node)
            else:
                roots.append(node)

        return roots

    @staticmethod
    def get_descendant_ids(
        db: Session,
        book_id: str,
        chapter_ids: list[str]
    ) -> list[str]:
        """Возвращает выбранные узлы и все их дочерние узлы без повторов."""

        selected = list(dict.fromkeys(
            str(item).strip()
            for item in chapter_ids
            if str(item).strip()
        ))
        if not selected:
            return []

        rows = db.query(Chapter.id, Chapter.parent_id).filter(
            Chapter.book_id == book_id
        ).all()

        children_by_parent: dict[str, list[str]] = {}
        existing_ids = set()

        for chapter_id, parent_id in rows:
            existing_ids.add(chapter_id)
            if parent_id is not None:
                children_by_parent.setdefault(parent_id, []).append(chapter_id)

        unknown = [chapter_id for chapter_id in selected if chapter_id not in existing_ids]
        if unknown:
            raise ValueError(
                "Не найдены главы книги: " + ", ".join(unknown)
            )

        result = []
        seen = set()
        stack = list(reversed(selected))

        while stack:
            current_id = stack.pop()
            if current_id in seen:
                continue
            seen.add(current_id)
            result.append(current_id)
            stack.extend(reversed(children_by_parent.get(current_id, [])))

        return result
