import re
from fastapi.responses import FileResponse
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from backend.app.db.database import get_db
from backend.app.schemas.document import (
    DocumentCreate,
    DocumentResponse,
    DocumentType,
)
from backend.app.services import document_service


router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)

UPLOAD_DIR = Path.cwd() / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 Mo


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    document_type: DocumentType = Form(...),
    supplier: str = Form(...),
    db: Session = Depends(get_db),
):
    if not file.filename or Path(file.filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=400,
            detail="Seuls les fichiers PDF sont autorisés.",
        )

    if not supplier.strip():
        raise HTTPException(
            status_code=422,
            detail="Le fournisseur est obligatoire.",
        )

    # Nom unique pour éviter les collisions de fichiers
    stored_filename = f"{uuid4().hex}.pdf"
    file_path = UPLOAD_DIR / stored_filename

    total_size = 0
    first_chunk = True

    try:
        with file_path.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                if first_chunk:
                    if not chunk.startswith(b"%PDF-"):
                        raise HTTPException(
                            status_code=400,
                            detail="Le contenu n'est pas un PDF valide.",
                        )
                    first_chunk = False

                total_size += len(chunk)

                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="Le fichier dépasse 10 Mo.",
                    )

                output.write(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="Le fichier est vide.",
            )

        document_data = DocumentCreate(
            filename=stored_filename,
            document_type=document_type,
            supplier=supplier.strip(),
        )

        return document_service.create_document(
            db,
            document_data,
        )

    except Exception:
        # Supprime le fichier si l'importation échoue
        file_path.unlink(missing_ok=True)
        raise

    finally:
        await file.close()


@router.post(
    "/",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_document(
    document: DocumentCreate,
    db: Session = Depends(get_db),
):
    return document_service.create_document(db, document)


@router.get(
    "/",
    response_model=list[DocumentResponse],
)
def list_documents(db: Session = Depends(get_db)):
    return document_service.list_documents(db)


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
)

@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
):
    document = document_service.get_document(db, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document introuvable",
        )

    # Les fichiers importés sont enregistrés avec un nom UUID
    if not re.fullmatch(r"[0-9a-f]{32}\.pdf", document.filename):
        raise HTTPException(
            status_code=404,
            detail="Aucun fichier PDF associé à ce document",
        )

    file_path = UPLOAD_DIR / document.filename

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Fichier PDF introuvable sur le serveur",
        )

    return FileResponse(
        path=file_path,
        media_type="application/pdf",
        filename=document.filename,
    )

def get_document(
    document_id: int,
    db: Session = Depends(get_db),
):
    document = document_service.get_document(db, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document introuvable",
        )

    return document
