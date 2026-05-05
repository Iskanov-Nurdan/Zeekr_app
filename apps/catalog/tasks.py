from celery import shared_task
from django.db import transaction

from .models import ProductCheckRequest
from .services import ProductAnalyzerService, UserActivityService
from .constants import CHECK_TYPE_OCR


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=2, retry_kwargs={"max_retries": 2})
def analyze_ocr_request_task(self, request_id):
    analyzer = ProductAnalyzerService()
    activity_service = UserActivityService()

    with transaction.atomic():
        request_obj = ProductCheckRequest.objects.select_for_update().get(pk=request_id)
        request_obj.processing_status = ProductCheckRequest.PROCESSING_STARTED
        request_obj.celery_task_id = self.request.id or request_obj.celery_task_id
        request_obj.save(update_fields=["processing_status", "celery_task_id", "updated_at"])

    try:
        request_obj = ProductCheckRequest.objects.get(pk=request_id)
        analyzer.analyze_ocr_request(request_obj)
        request_obj.processing_status = ProductCheckRequest.PROCESSING_COMPLETED
        request_obj.save(update_fields=["processing_status", "updated_at"])
        if request_obj.created_by_id:
            activity_service.record_history(
                user=request_obj.created_by,
                check_type=CHECK_TYPE_OCR,
                query=request_obj.title or f"OCR #{request_obj.pk}",
                result_status=request_obj.final_status,
                ocr_request=request_obj,
            )
        return {"request_id": request_id, "status": request_obj.processing_status}
    except Exception:
        ProductCheckRequest.objects.filter(pk=request_id).update(
            processing_status=ProductCheckRequest.PROCESSING_FAILED
        )
        raise
