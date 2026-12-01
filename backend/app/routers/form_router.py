from fastapi import APIRouter

from app.schemas.form import FormRequest, FormResponse
from app.services.form_service import FormService


router = APIRouter(
	prefix="/api/v1/use-cases/uc03",
	tags=["UC03 - Requirement to Form"],
)


@router.post(
	"/generate",
	response_model=FormResponse,
	response_model_exclude_none=True,
)
def generate_form(request: FormRequest) -> FormResponse:
	return FormService.generate(request.requirement)
