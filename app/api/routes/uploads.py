"""File and direct-text ingestion endpoints."""
import hashlib
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from psycopg.errors import UniqueViolation

from app.api.schemas import (
    DocumentAcceptedResponse,
    DocumentDeduplicatedResponse,
    TextIngestionRequest,
)
from app.config import get_settings
from app.ingestion.repository import Repository
from app.ingestion.runner import run_ingestion_guarded
from app.ingestion.validation import (
    UnsupportedFileTypeError,
    resolve_text_ingestion_storage,
    resolve_upload_type,
)

router = APIRouter(prefix="/documents", tags=["documents"])
_UPLOAD_BUFFER = 1024 * 1024

_UPLOAD_DESCRIPTION = """\
Upload a document and start asynchronous ingestion.

**Request**: `multipart/form-data` with a single `file` field.

**Supported types** (by extension): `.pdf`, `.docx`, `.xlsx`, `.csv`, `.txt`, `.md`.
The maximum file size is set by `MAX_UPLOAD_MB` (default 50 MB).

Same deduplication and background pipeline as documented in `docs/ingestion.en.md`.
Poll `GET /documents/{document_id}` until ingestion finishes.
"""

_TEXT_INGESTION_DESCRIPTION = """\
Ingest UTF-8 text without uploading a file.

**Request**: JSON with `text` and optional `name`. Use a `.txt` or `.md` file name so
the stored document is processed as plain text or Markdown respectively.

The size limit (`MAX_UPLOAD_MB`) applies to the UTF-8 encoded `text` field.
"""


async def _accept_stored_file(
    request: Request,
    background_tasks: BackgroundTasks,
    *,
    name: str,
    tmp_path: Path,
    file_hash: str,
    size: int,
    extension: str,
    mime_type: str,
):
    settings = get_settings()
    repo = Repository(request.app.state.db_pool)
    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    final_path = storage_dir / f"{file_hash}{extension}"

    existing = await repo.find_by_file_hash(file_hash)
    if existing is not None:
        tmp_path.unlink(missing_ok=True)
        return JSONResponse(
            status_code=200,
            content={
                "document_id": str(existing["id"]),
                "status": existing["status"],
                "deduplicated": True,
            },
        )

    if not final_path.exists():
        tmp_path.rename(final_path)
    else:
        tmp_path.unlink(missing_ok=True)

    try:
        document_id, job_id = await repo.create_document_with_job(
            name=name,
            file_path=str(final_path),
            mime_type=mime_type,
            size=size,
            file_hash=file_hash,
        )
    except UniqueViolation:
        existing = await repo.find_by_file_hash(file_hash)
        return JSONResponse(
            status_code=200,
            content={
                "document_id": str(existing["id"]),
                "status": existing["status"],
                "deduplicated": True,
            },
        )

    background_tasks.add_task(
        run_ingestion_guarded,
        request.app.state.db_pool,
        settings,
        document_id,
        job_id,
    )
    return {"document_id": str(document_id), "job_id": str(job_id), "status": "processing"}


@router.post(
    "",
    status_code=202,
    response_model=DocumentAcceptedResponse,
    summary="Upload a document and start ingestion",
    description=_UPLOAD_DESCRIPTION,
    responses={
        200: {"model": DocumentDeduplicatedResponse},
        413: {"description": "File exceeds MAX_UPLOAD_MB."},
        415: {"description": "Unsupported file type."},
    },
)
async def upload_document(
    request: Request, background_tasks: BackgroundTasks, file: UploadFile = File(...)
):
    settings = get_settings()
    try:
        extension, mime_type = resolve_upload_type(file.filename)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = storage_dir / f".upload-{uuid4().hex}"
    sha256 = hashlib.sha256()
    size = 0
    try:
        with open(tmp_path, "wb") as output:
            while chunk := await file.read(_UPLOAD_BUFFER):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise HTTPException(status_code=413, detail="File too large")
                sha256.update(chunk)
                output.write(chunk)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return await _accept_stored_file(
        request,
        background_tasks,
        name=file.filename or f"document{extension}",
        tmp_path=tmp_path,
        file_hash=sha256.hexdigest(),
        size=size,
        extension=extension,
        mime_type=mime_type,
    )


@router.post(
    "/text",
    status_code=202,
    response_model=DocumentAcceptedResponse,
    summary="Ingest text directly",
    description=_TEXT_INGESTION_DESCRIPTION,
    responses={
        200: {"model": DocumentDeduplicatedResponse},
        413: {"description": "Text exceeds MAX_UPLOAD_MB."},
        422: {"description": "Empty or whitespace-only text, or unsupported `name` extension."},
    },
)
async def ingest_text(
    request: Request,
    background_tasks: BackgroundTasks,
    body: TextIngestionRequest,
):
    settings = get_settings()
    data = body.text.encode("utf-8")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Text too large")
    if not body.text.strip():
        raise HTTPException(status_code=422, detail="Text must not be empty")
    try:
        extension, mime_type = resolve_text_ingestion_storage(body.name)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    storage_dir = Path(settings.storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = storage_dir / f".upload-{uuid4().hex}"
    tmp_path.write_bytes(data)
    return await _accept_stored_file(
        request,
        background_tasks,
        name=body.name,
        tmp_path=tmp_path,
        file_hash=hashlib.sha256(data).hexdigest(),
        size=len(data),
        extension=extension,
        mime_type=mime_type,
    )
