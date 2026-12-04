from fastapi import APIRouter

from app.schemas.accessibility import (
    AccessibilityReviewRequest,
    AccessibilityReviewResponse,
)
from app.services.accessibility_service import AccessibilityService


router = APIRouter(
    prefix="/api/v1/use-cases/uc06",
    tags=["UC06 - Accessibility Reviewer"],
)


@router.post(
    "/review",
    response_model=AccessibilityReviewResponse,
    response_model_exclude_none=True,
)
def review_accessibility(
    request: AccessibilityReviewRequest,
) -> AccessibilityReviewResponse:
    return AccessibilityService.review(request)