
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.document import Document
from backend.app.schemas.document import DocumentCreate


def create_document(
    db: Session,
    data: DocumentCreate
) -> Document:

    document = Document(
        filename=data.filename,
        document_type=data.document_type.value,
        supplier=data.supplier,
        status="registered"
    )

    try:
        db.add(document)
        db.flush()
        db.refresh(document)
        # Détache après chargement : aucune requête après le commit.
        db.expunge(document)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return document


def list_documents(db: Session) -> list[Document]:
    statement = select(Document).order_by(Document.id.desc())
    return list(db.scalars(statement).all())


def get_document(db: Session, document_id: int) -> Document | None:
    return db.get(Document, document_id)
