import asyncio
import json
from urllib.parse import urlsplit

from fastapi import FastAPI

from app.auth import get_current_user
from app.dependencies import get_device_service
from app.main import request_id_middleware
from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.routes.devices import router as devices_router
from app.services.device_service import DeviceService


def make_service() -> DeviceService:
	repository = InMemoryDeviceRepository()
	service = DeviceService(repository)
	for device_id, name, device_type, ip_address, status in (
		("router-02", "Branch Router", "router", "192.0.2.2", "offline"),
		("switch-01", "Core Switch", "switch", "192.0.2.3", "online"),
		("router-01", "Core Router", "router", "192.0.2.1", "online"),
	):
		service.register(
			DeviceCreate(
				device_id=device_id,
				name=name,
				device_type=device_type,
				ip_address=ip_address,
				status=status,
			)
		)
	return service


def make_app() -> FastAPI:
	app = FastAPI()
	app.include_router(devices_router)
	app.middleware("http")(request_id_middleware)
	app.dependency_overrides[get_device_service] = make_service
	app.dependency_overrides[get_current_user] = lambda: None
	return app


def request(
	app: FastAPI, path: str, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, str], list[dict[str, object]]]:
	parsed_path = urlsplit(path)
	messages: list[dict] = []

	async def run_request() -> None:
		async def receive() -> dict:
			return {"type": "http.request", "body": b"", "more_body": False}

		async def send(message: dict) -> None:
			messages.append(message)

		scope = {
			"type": "http",
			"asgi": {"version": "3.0", "spec_version": "2.3"},
			"http_version": "1.1",
			"method": "GET",
			"scheme": "http",
			"path": parsed_path.path,
			"raw_path": parsed_path.path.encode(),
			"query_string": parsed_path.query.encode(),
			"headers": [
				(name.lower().encode(), value.encode())
				for name, value in (headers or {}).items()
			],
			"client": ("testclient", 50000),
			"server": ("testserver", 80),
			"root_path": "",
		}
		await app(scope, receive, send)

	asyncio.run(run_request())
	response_start = next(message for message in messages if message["type"] == "http.response.start")
	response_body = b"".join(
		message.get("body", b"")
		for message in messages
		if message["type"] == "http.response.body"
	)
	return (
		response_start["status"],
		{key.decode(): value.decode() for key, value in response_start["headers"]},
		json.loads(response_body),
	)


def test_list_devices_filters_sorts_and_paginates() -> None:
	status_code, _, body = request(
		make_app(), "/devices?status=online&device_type=router&search=core&limit=1"
	)

	assert status_code == 200
	assert [device["device_id"] for device in body] == ["router-01"]


def test_list_devices_without_pagination_returns_all_sorted() -> None:
	_, _, body = request(make_app(), "/devices")

	assert [device["device_id"] for device in body] == [
		"router-01",
		"router-02",
		"switch-01",
	]


def test_offset_without_limit_uses_default_page_size(monkeypatch) -> None:
	import app.services.device_service as device_service_module

	monkeypatch.setattr(device_service_module, "DEFAULT_PAGE_SIZE", 1)
	_, _, body = request(make_app(), "/devices?offset=1")

	assert [device["device_id"] for device in body] == ["router-02"]


def test_invalid_pagination_returns_422_with_request_id() -> None:
	for params in ("limit=0", "limit=101", "offset=-1"):
		status_code, headers, _ = request(
			make_app(), f"/devices?{params}", headers={"X-Request-ID": "test-id"}
		)
		assert status_code == 422
		assert headers["x-request-id"] == "test-id"
