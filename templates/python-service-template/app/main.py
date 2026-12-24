import os

from fastapi import FastAPI
from hestia_common import input_errors
from hestia_common.logging_utils import create_log_control_router, setup_service_logging
from hestia_common.web_origin import accept_home_pages

from .core.service_contract import HestiaServiceBase, ServiceDescriptor


class TemplateService(HestiaServiceBase):
    def build_capabilities(self) -> dict[str, str]:
        return {
            "health_check": "/health",
        }


SERVICE_NAME = os.getenv("SERVICE_NAME", "template_service")
SERVICE_BASE_URL = os.getenv("SERVICE_BASE_URL", "http://template_service:8099")
SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")
SERVICE_TYPE = os.getenv("SERVICE_TYPE", "integration")
SERVICE_TAGS = [
    tag.strip().lower()
    for tag in os.getenv("SERVICE_TAGS", SERVICE_TYPE).split(",")
    if tag.strip()
]

logger, log_buffer = setup_service_logging(f"hestia_{SERVICE_NAME}")
service = TemplateService(
    ServiceDescriptor(
        name=SERVICE_NAME,
        base_url=SERVICE_BASE_URL,
        service_type=SERVICE_TYPE,
        service_version=SERVICE_VERSION,
        tags=SERVICE_TAGS,
    )
)

app = FastAPI(title="Hestia Template Service", version=SERVICE_VERSION)
input_errors.accept(app)   # a wrong date or number from the caller = 422, never a crash
accept_home_pages(app)     # pages of other sites cannot call this port
app.include_router(create_log_control_router(f"hestia_{SERVICE_NAME}"))


@app.on_event("startup")
def register_on_hub_startup():
    service.keep_registered(logger)


@app.get("/api/logs")
def get_logs(limit: int = 200, level: str | None = None, contains: str | None = None):
    """The latest log lines (System health reads them through Hub, like every service's)."""
    logs = log_buffer.query(limit=limit, level=level, contains=contains)
    return {"service": f"hestia_{SERVICE_NAME}", "count": len(logs), "logs": logs}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "service_type": service.descriptor.service_type,
        "tags": service.descriptor.tags,
    }
