from __future__ import annotations

from typing import Any

from .capabilities import build_capabilities
from .service_contract import HestiaServiceBase
from .webui_plugin import ui


class HephaestusService(HestiaServiceBase):
    def build_capabilities(self) -> dict[str, Any]:
        caps = build_capabilities()
        caps.setdefault("when_to_use", "the assistant itself: the link to open it from outside home (Cloudflare tunnel, "
                                       "address, URL, phone app away from home), the computers it runs on, updates, "
                                       "development tasks, repairs")
        caps.setdefault("manual", "forge_develop starts a development task only on an explicit build request or a "
                                  "«yes» to the proposal; forge_tasks/forge_status/forge_task read; approve, reject, "
                                  "pause, rollback only when the owner says so. updates_*: Hestia updates. away_status: the "
                                  "tunnel and its link from outside home, also for the app on phone and tablet; "
                                  "away_enable turns it on or off. machines_*: other COMPUTERS lent to the "
                                  "assistant, never the phone nor the link from outside.")
        caps.setdefault("title", "Development")
        caps["mcp_endpoint"] = f"{self.descriptor.base_url.rstrip('/')}/mcp"
        caps.update(ui.capabilities(self.descriptor.base_url))   # WebUI plugin manifest (System)
        return caps
