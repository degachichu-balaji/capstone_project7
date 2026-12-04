from fastapi import APIRouter, Depends

from app.auth import get_current_user
from app.dependencies import get_analytics_repository
from app.models import DeviceAnalyticsResponse
from app.repositories.sqlalchemy_analytics_repository import (
	SQLAlchemyAnalyticsRepository,
)


router = APIRouter(prefix="/analytics", tags=["analytics"], dependencies=[Depends(get_current_user)])


@router.get("/devices", response_model=DeviceAnalyticsResponse)
def get_device_analytics(
	repository: SQLAlchemyAnalyticsRepository = Depends(get_analytics_repository),
) -> DeviceAnalyticsResponse:
	return repository.get_device_analytics()
