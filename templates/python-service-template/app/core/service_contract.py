import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import requests


@dataclass
class ServiceDescriptor:
    name: str
    base_url: str
    health_endpoint: str = "/health"
    service_type: str = "integration"
    service_version: str = "1.0.0"
    tags: list[str] = field(default_factory=lambda: ["integration"])
    capabilities: dict[str, Any] = field(default_factory=dict)


class HestiaServiceBase(ABC):
    def __init__(self, descriptor: ServiceDescriptor):
        self.descriptor = descriptor
        self.hub_api_url = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api").rstrip("/")

    @abstractmethod
    def build_capabilities(self) -> dict[str, Any]:
        raise NotImplementedError

    def registration_payload(self) -> dict[str, Any]:
        payload = {
            "name": self.descriptor.name,
            "base_url": self.descriptor.base_url,
            "health_endpoint": self.descriptor.health_endpoint,
            "service_type": self.descriptor.service_type,
            "service_version": self.descriptor.service_version,
            "tags": self.descriptor.tags,
            "capabilities": self.build_capabilities(),
        }
        return payload

    def register_to_hub(self, timeout_seconds: int = 4) -> None:
        requests.post(
            f"{self.hub_api_url}/registry/register",
            json=self.registration_payload(),
            timeout=timeout_seconds,
        ).raise_for_status()

    def keep_registered(self, logger: logging.Logger, every_seconds: float = 60) -> None:
        """In the background: Hub can start later than this service, or restart and forget it."""
        def loop() -> None:
            registered = False
            while True:
                try:
                    self.register_to_hub()
                    if not registered:
                        logger.info("event=hub_registered service=%s", self.descriptor.name)
                    registered = True
                except Exception as exc:
                    registered = False
                    logger.warning("[🔄] event=hub_register_failed service=%s error=%s", self.descriptor.name, exc)
                time.sleep(every_seconds if registered else 5)
        threading.Thread(target=loop, name="hub-registration", daemon=True).start()
