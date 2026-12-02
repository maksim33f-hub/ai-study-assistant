import chromadb

from app.core.config import settings


def get_chroma_client():
    settings.CHROMA_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    return chromadb.PersistentClient(
        path=str(settings.CHROMA_DIR)
    )