from fastapi import APIRouter

from app.schemas.ui_test import UITestSuiteRequest, UITestSuiteResponse
from app.services.ui_test_service import UITestService


router = APIRouter(
    prefix="/api/v1/use-cases/uc13",
    tags=["UC13 - UI Test Case Generator"],
)


@router.post(
    "/generate",
    response_model=UITestSuiteResponse,
    response_model_exclude_none=True,
)
def generate_ui_test_suite(request: UITestSuiteRequest) -> UITestSuiteResponse:
    return UITestService.generate(request)
