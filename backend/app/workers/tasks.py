import os
import logging
import traceback
import uuid
from typing import List, Dict, Any
from celery import shared_task
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.minio_client import minio_client
from app.core.qdrant_client import qdrant_client
from app.db.session import SessionLocal
from app.db.base import Document

logger = logging.getLogger(__name__)

# Simple, high-quality character-based text splitter with overlap
def split_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 200) -> List[str]:
    if not text:
        return []
    chunks = []
    start = 0
    text_len = len(text)
    while start < text_len:
        end = min(start + chunk_size, text_len)
        # Try to find a space near the end of the chunk to avoid splitting words
        if end < text_len:
            space_idx = text.rfind(" ", start, end)
            if space_idx != -1 and space_idx > start + (chunk_size // 2):
                end = space_idx
        chunks.append(text[start:end].strip())
        start = end - chunk_overlap
        if start >= text_len or chunk_size <= chunk_overlap:
            break
    return chunks

# Local embedding generator with mock fallback for speed & offline compatibility
def get_embedding(text: str) -> List[float]:
    # 1. Try Ollama if selected
    if settings.LLM_PROVIDER == "ollama":
        try:
            import requests
            url = f"{settings.OLLAMA_URL}/api/embeddings"
            response = requests.post(
                url, 
                json={"model": settings.EMBEDDING_MODEL, "prompt": text},
                timeout=5
            )
            if response.status_code == 200:
                return response.json().get("embedding", [])
        except Exception as e:
            logger.warning(f"Ollama embedding failed, trying local sentence-transformers. Error: {e}")

    # 2. Try sentence-transformers
    try:
        from sentence_transformers import SentenceTransformer
        # Cache the model on module scope to avoid re-loading on each invocation
        if not hasattr(get_embedding, "model"):
            get_embedding.model = SentenceTransformer(settings.EMBEDDING_MODEL)
        
        vector = get_embedding.model.encode(text).tolist()
        return vector
    except Exception as e:
        logger.warning(
            f"Sentence-Transformers not available or failed. "
            f"Generating mock embedding for local offline testing. Error: {e}"
        )
        
    # 3. Mock fallback: generate deterministic float vector based on text hash
    import hashlib
    h = hashlib.sha256(text.encode("utf-8")).digest()
    mock_vector = []
    # Generate 384 dimensional vector
    for i in range(384):
        val = (h[i % len(h)] * (i + 1)) % 1000
        mock_vector.append(val / 1000.0)
    return mock_vector

def parse_document(file_bytes: bytes, filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    text = ""

    if ext == ".txt":
        text = file_bytes.decode("utf-8", errors="ignore")
    elif ext == ".pdf":
        try:
            from pypdf import PdfReader
            import io
            reader = PdfReader(io.BytesIO(file_bytes))
            text = ""
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        except Exception as e:
            raise ValueError(f"Failed to parse PDF file: {e}")
    elif ext == ".docx":
        try:
            from docx import Document as DocxDocument
            import io
            doc = DocxDocument(io.BytesIO(file_bytes))
            text = "\n".join([p.text for p in doc.paragraphs])
        except Exception as e:
            raise ValueError(f"Failed to parse DOCX file: {e}")
    else:
        raise ValueError(f"Unsupported file format: {ext}")

    return text.strip()

@shared_task(name="app.workers.tasks.process_document_task")
def process_document_task(doc_id: str, tenant_id: str):
    logger.info(f"Starting ingestion for document {doc_id} under tenant {tenant_id}")
    db: Session = SessionLocal()
    
    try:
        # 1. Fetch document metadata
        doc = db.query(Document).filter(Document.id == doc_id, Document.tenant_id == tenant_id).first()
        if not doc:
            logger.error(f"Document {doc_id} not found in database.")
            return

        db.query(Document).filter(Document.id == doc_id).update({"status": "processing"})
        db.commit()

        # 2. Download/read file content
        file_bytes = b""
        if doc.minio_key.startswith("local://"):
            local_path = doc.minio_key.replace("local://", "")
            with open(local_path, "rb") as f:
                file_bytes = f.read()
        else:
            if not minio_client:
                raise ValueError("MinIO client is not initialized, cannot fetch remote document.")
            response = minio_client.get_object(settings.MINIO_BUCKET_NAME, doc.minio_key)
            try:
                file_bytes = response.read()
            finally:
                response.close()
                response.release_conn()

        # 3. Parse file text
        parsed_text = parse_document(file_bytes, doc.filename)
        if not parsed_text:
            raise ValueError("Parsed text content is empty.")

        # 4. Chunk text
        chunks = split_text(parsed_text, chunk_size=800, chunk_overlap=150)
        logger.info(f"Split {doc.filename} into {len(chunks)} chunks.")

        # 5. Embed and Index chunks in Qdrant
        if qdrant_client:
            collection_name = "tenant_documents"
            
            # Determine vector size based on first chunk
            if chunks:
                sample_embedding = get_embedding(chunks[0])
                vector_size = len(sample_embedding)
                
                # Check / Create collection
                try:
                    collections = qdrant_client.get_collections()
                    collection_names = [c.name for c in collections.collections]
                    if collection_name not in collection_names:
                        from qdrant_client.http import models as qmodels
                        qdrant_client.create_collection(
                            collection_name=collection_name,
                            vectors_config=qmodels.VectorParams(
                                size=vector_size,
                                distance=qmodels.Distance.COSINE
                            )
                        )
                        logger.info(f"Created Qdrant collection: {collection_name} (dimensions: {vector_size})")
                except Exception as e:
                    logger.warning(f"Could not verify or create collection in Qdrant: {e}")

                # Prepare points
                from qdrant_client.http import models as qmodels
                points = []
                for idx, chunk in enumerate(chunks):
                    embedding = get_embedding(chunk)
                    
                    # Store tenant_id in payload for strict multi-tenant filtering
                    payload = {
                        "tenant_id": tenant_id,
                        "document_id": doc_id,
                        "filename": doc.filename,
                        "text": chunk,
                        "chunk_index": idx
                    }
                    
                    point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_id}-{idx}"))
                    points.append(
                        qmodels.PointStruct(
                            id=point_id,
                            vector=embedding,
                            payload=payload
                        )
                    )

                # Upsert points
                if points:
                    qdrant_client.upsert(
                        collection_name=collection_name,
                        points=points
                    )
                    logger.info(f"Successfully loaded {len(points)} vectors to Qdrant.")
        else:
            logger.warning("Qdrant client offline. Vector upload skipped (run in mock mode).")

        # 6. Update document status to done
        db.query(Document).filter(Document.id == doc_id).update({"status": "done"})
        db.commit()
        logger.info(f"Completed ingestion for document {doc_id} successfully.")

    except Exception as e:
        logger.error(f"Failed ingestion for document {doc_id}. Error: {e}")
        logger.error(traceback.format_exc())
        db.query(Document).filter(Document.id == doc_id).update({"status": "failed"})
        db.commit()
    finally:
        db.close()
