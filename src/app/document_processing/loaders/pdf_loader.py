from dataclasses import dataclass

import pymupdf


@dataclass
class PdfPage:
    page_number: int
    text: str


@dataclass
class PdfDocument:
    title: str
    page_count: int
    pages: list[PdfPage]
    toc: list


def load_pdf(file_path: str) -> PdfDocument:
    try:
        with pymupdf.open(file_path) as document:

            if document.needs_pass:
                raise ValueError("PDF защищён паролем.")

            pages = []

            for page_number, page in enumerate(document, start=1):
                text = page.get_text("text", sort=True)

                pages.append(
                    PdfPage(
                        page_number=page_number,
                        text=text.strip()
                    )
                )

            if not any(page.text for page in pages):
                raise ValueError(
                    "В PDF не найден извлекаемый текст. "
                    "Возможно, документ является сканированным."
                )

            metadata = document.metadata or {}

            title = metadata.get("title") or "Untitled"

            return PdfDocument(
                title=title,
                page_count=document.page_count,
                pages=pages,
                toc=document.get_toc(simple=True)
            )

    except ValueError:
        raise

    except Exception as error:
        raise ValueError(
            f"Не удалось обработать PDF: {error}"
        ) from error
