import logging
from qdrant_client import QdrantClient
from app.core.config import settings

logger = logging.getLogger(__name__)

qdrant_client = None

try:
    qdrant_client = QdrantClient(
        url=settings.QDRANT_URL,
        api_key=settings.QDRANT_API_KEY
    )
except Exception as e:
    logger.warning(
        f"Could not connect to Qdrant at {settings.QDRANT_URL}. "
        f"Vector operations will run in offline/mock mode if needed. Error: {e}"
    )
