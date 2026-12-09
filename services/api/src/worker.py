import logging
from celery import Celery
from .config import settings
from .services.ingestion_worker import process_document

logger = logging.getLogger(__name__)

celery_app = Celery(
    "researchpilot",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@celery_app.task(
    name="tasks.process_document",
    bind=True,
    max_retries=3,
    default_retry_delay=5,
)
def process_document_task(self, document_id: str) -> bool:
    """Celery task wrapping synchronous document ingestion with bounded exponential backoff."""
    try:
        success = process_document(document_id)
        if not success:
            logger.warning(f"Ingestion worker returned False for document_id={document_id}")
        return success
    except Exception as exc:
        logger.exception(f"Celery task failed for document_id={document_id}: {exc}")
        countdown = 2 ** self.request.retries
        raise self.retry(exc=exc, countdown=countdown)
