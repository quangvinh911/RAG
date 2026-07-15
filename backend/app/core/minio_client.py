import logging
from minio import Minio
from app.core.config import settings

logger = logging.getLogger(__name__)

minio_client = None

try:
    minio_client = Minio(
        settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=settings.MINIO_SECURE
    )
    # Ensure bucket exists
    # We do a silent check, catching exceptions if MinIO is not online yet
    if not minio_client.bucket_exists(settings.MINIO_BUCKET_NAME):
        minio_client.make_bucket(settings.MINIO_BUCKET_NAME)
        logger.info(f"Created MinIO bucket: {settings.MINIO_BUCKET_NAME}")
except Exception as e:
    logger.warning(
        f"Could not connect to MinIO or initialize bucket '{settings.MINIO_BUCKET_NAME}'. "
        f"MinIO will operate in offline/mock mode if needed. Error: {e}"
    )
