import io
import os
import uuid
import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, BackgroundTasks
from sqlalchemy.orm import Session

from app.api import deps
from app.core.config import settings
from app.core.minio_client import minio_client
from app.core.qdrant_client import qdrant_client
from app.db.base import Document
from app.schemas import DocumentResponse

router = APIRouter()
logger = logging.getLogger(__name__)

LOCAL_STORAGE_DIR = "local_storage"

@router.post("/upload", response_model=DocumentResponse)
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(deps.get_db),
    tenant_id: str = Depends(deps.get_current_tenant_id),
    _manager = Depends(deps.require_roles({"owner", "admin"}))
):
    # Allowed file extensions
    allowed_extensions = {".pdf", ".docx", ".txt"}
    _, ext = os.path.splitext(file.filename)
    if ext.lower() not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Please upload PDF, DOCX or TXT files."
        )

    doc_id = str(uuid.uuid4())
    minio_key = f"tenants/{tenant_id}/{doc_id}/{file.filename}"

    # Try storing to MinIO, fallback to local storage if offline
    file_bytes = file.file.read()
    use_offline_fallback = False
    
    if minio_client:
        try:
            minio_client.put_object(
                settings.MINIO_BUCKET_NAME,
                minio_key,
                io.BytesIO(file_bytes),
                len(file_bytes),
                content_type=file.content_type
            )
            logger.info(f"Uploaded file {file.filename} to MinIO key {minio_key}")
        except Exception as e:
            logger.warning(f"MinIO write failed, falling back to local file storage. Error: {e}")
            use_offline_fallback = True
    else:
        use_offline_fallback = True

    if use_offline_fallback:
        # Create local fallback directory
        fallback_path = os.path.join(LOCAL_STORAGE_DIR, tenant_id, doc_id)
        os.makedirs(fallback_path, exist_ok=True)
        file_path = os.path.join(fallback_path, file.filename)
        with open(file_path, "wb") as f:
            f.write(file_bytes)
        minio_key = f"local://{file_path}"
        logger.info(f"Stored file {file.filename} to local path {file_path}")

    # Register in database
    db_doc = Document(
        id=doc_id,
        filename=file.filename,
        minio_key=minio_key,
        tenant_id=tenant_id,
        status="pending"
    )
    db.add(db_doc)
    db.commit()
    db.refresh(db_doc)

    # Dispatch ingestion task.
    # If Celery is not active/available (or if Redis is offline), run it as a FastAPI background task
    # to guarantee the app remains functional without Docker.
    from app.workers.tasks import process_document_task
    
    # We test Celery availability by importing the celery_app and seeing if we can send a task.
    # In local development, if Redis is down, Celery delay() will fail. We catch this and run synchronously/async locally.
    dispatched_to_celery = False
    try:
        from app.core.celery_app import celery_app
        # Ping broker to verify it's active
        celery_app.broker_connection().ensure_connection(max_retries=1, timeout=1)
        # Dispatch asynchronously via Celery
        process_document_task.delay(doc_id=doc_id, tenant_id=tenant_id)
        dispatched_to_celery = True
        logger.info(f"Dispatched document {doc_id} to Celery queue.")
    except Exception as e:
        logger.warning(f"Celery queue unavailable ({e}). Falling back to local background execution.")
        
    if not dispatched_to_celery:
        # Run using FastAPI background task (sync worker pipeline execution)
        # Note: We import the function directly and run it
        background_tasks.add_task(
            process_document_task, doc_id=doc_id, tenant_id=tenant_id
        )

    return db_doc

@router.get("/", response_model=List[DocumentResponse])
def list_documents(
    db: Session = Depends(deps.get_db),
    tenant_id: str = Depends(deps.get_current_tenant_id)
):
    # Enforce strict isolation: filter only documents matching user's tenant_id
    docs = db.query(Document).filter(Document.tenant_id == tenant_id).all()
    return docs

@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: str,
    db: Session = Depends(deps.get_db),
    tenant_id: str = Depends(deps.get_current_tenant_id),
    _manager = Depends(deps.require_roles({"owner", "admin"}))
):
    # Enforce strict isolation: verify the document exists and belongs to this tenant
    doc = db.query(Document).filter(
        Document.id == doc_id, 
        Document.tenant_id == tenant_id
    ).first()
    
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or access denied."
        )

    # 1. Delete from MinIO or local filesystem
    if doc.minio_key.startswith("local://"):
        local_path = doc.minio_key.replace("local://", "")
        if os.path.exists(local_path):
            try:
                os.remove(local_path)
                # Cleanup empty folders
                parent_dir = os.path.dirname(local_path)
                if not os.listdir(parent_dir):
                    os.rmdir(parent_dir)
            except Exception as e:
                logger.error(f"Failed to delete local file: {e}")
    else:
        if minio_client:
            try:
                minio_client.remove_object(settings.MINIO_BUCKET_NAME, doc.minio_key)
            except Exception as e:
                logger.error(f"Failed to delete file from MinIO: {e}")

    # 2. Delete vectors from Qdrant associated with this tenant_id and doc_id
    if qdrant_client:
        try:
            # Construct a filter to delete points for this specific tenant + document
            qdrant_client.delete(
                collection_name="tenant_documents",
                points_selector=qdrant_client.models.Filter(
                    must=[
                        qdrant_client.models.FieldCondition(
                            key="tenant_id",
                            match=qdrant_client.models.MatchValue(value=tenant_id)
                        ),
                        qdrant_client.models.FieldCondition(
                            key="document_id",
                            match=qdrant_client.models.MatchValue(value=doc_id)
                        )
                    ]
                )
            )
            logger.info(f"Deleted vectors in Qdrant for document {doc_id} under tenant {tenant_id}")
        except Exception as e:
            logger.error(f"Failed to delete vectors from Qdrant: {e}")

    # 3. Delete from relational database (cascading delete)
    db.delete(doc)
    db.commit()

    return status.HTTP_204_NO_CONTENT
