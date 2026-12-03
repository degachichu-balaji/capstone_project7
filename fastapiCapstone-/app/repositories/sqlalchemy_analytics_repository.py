from datetime import timezone

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AlertRow, DeviceRow
from app.models import (
	DeviceAlertCount,
	DeviceAnalyticsResponse,
	DeviceTypeStatusCount,
	LatestDeviceAlert,
)


class SQLAlchemyAnalyticsRepository:
	def __init__(self, session: Session) -> None:
		self._session = session

	def get_device_analytics(self) -> DeviceAnalyticsResponse:
		valid_device_types = or_(
			DeviceRow.device_type == "router",
			DeviceRow.device_type == "switch",
			DeviceRow.device_type == "server",
		)
		status_totals = self._session.execute(
			select(
				func.count(DeviceRow.device_id),
				func.count(
					case(
						(
							and_(DeviceRow.status == "online", valid_device_types),
							1,
						)
					)
				),
				func.count(
					case(
						(
							and_(DeviceRow.status == "offline", valid_device_types),
							1,
						)
					)
				),
			)
		).one()

		type_status_rows = self._session.execute(
			select(
				DeviceRow.device_type,
				DeviceRow.status,
				func.count(DeviceRow.device_id).label("device_count"),
			)
			.where(
				and_(
					or_(DeviceRow.status == "online", DeviceRow.status == "offline"),
					valid_device_types,
				)
			)
			.group_by(DeviceRow.device_type, DeviceRow.status)
			.order_by(DeviceRow.device_type, DeviceRow.status)
		).all()

		alert_totals = self._session.scalar(select(func.count(AlertRow.id))) or 0

		alert_counts_query = (
			select(
				DeviceRow.device_id,
				DeviceRow.name,
				DeviceRow.device_type,
				DeviceRow.status,
				func.count(AlertRow.id).label("alert_count"),
			)
			.select_from(DeviceRow)
			.outerjoin(AlertRow, DeviceRow.device_id == AlertRow.device_id)
			.group_by(
				DeviceRow.device_id,
				DeviceRow.name,
				DeviceRow.device_type,
				DeviceRow.status,
			)
			.order_by(DeviceRow.device_id)
		)
		alert_count_rows = self._session.execute(alert_counts_query).all()

		repeated_alert_rows = self._session.execute(
			select(
				DeviceRow.device_id,
				DeviceRow.name,
				DeviceRow.device_type,
				DeviceRow.status,
				func.count(AlertRow.id).label("alert_count"),
			)
			.select_from(DeviceRow)
			.join(AlertRow, DeviceRow.device_id == AlertRow.device_id)
			.group_by(
				DeviceRow.device_id,
				DeviceRow.name,
				DeviceRow.device_type,
				DeviceRow.status,
			)
			.having(func.count(AlertRow.id) > 1)
			.order_by(func.count(AlertRow.id).desc(), DeviceRow.device_id)
		).all()

		ranked_alerts = (
			select(
				AlertRow.id.label("id"),
				AlertRow.device_id.label("device_id"),
				AlertRow.message.label("message"),
				AlertRow.timestamp.label("timestamp"),
				func.row_number()
				.over(
					partition_by=AlertRow.device_id,
					order_by=(AlertRow.timestamp.desc(), AlertRow.id.desc()),
				)
				.label("alert_rank"),
			)
			.subquery()
		)
		latest_alert_rows = self._session.execute(
			select(
				ranked_alerts.c.id,
				ranked_alerts.c.device_id,
				ranked_alerts.c.message,
				ranked_alerts.c.timestamp,
			)
			.where(ranked_alerts.c.alert_rank == 1)
			.order_by(ranked_alerts.c.timestamp.desc(), ranked_alerts.c.id.desc())
		).all()

		def to_alert_count(row) -> DeviceAlertCount:
			return DeviceAlertCount(
				device_id=row.device_id,
				name=row.name,
				device_type=row.device_type,
				status=row.status,
				alert_count=row.alert_count,
			)

		return DeviceAnalyticsResponse(
			total_devices=status_totals[0],
			online_count=status_totals[1],
			offline_count=status_totals[2],
			counts_by_type_and_status=[
				DeviceTypeStatusCount(
					device_type=row.device_type,
					status=row.status,
					count=row.device_count,
				)
				for row in type_status_rows
			],
			total_alerts=alert_totals,
			alert_counts_per_device=[
				to_alert_count(row) for row in alert_count_rows
			],
			repeated_alert_devices=[
				to_alert_count(row) for row in repeated_alert_rows
			],
			latest_alerts=[
				LatestDeviceAlert(
					id=row.id,
					device_id=row.device_id,
					message=row.message,
					timestamp=(
						row.timestamp.replace(tzinfo=timezone.utc)
						if row.timestamp.tzinfo is None
						else row.timestamp
					),
				)
				for row in latest_alert_rows
			],
		)
