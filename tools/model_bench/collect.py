"""Step 1 of the model bench: what Oracle really sends (persona, rules, tool schemas), written to a file.

Runs INSIDE the Oracle container; it only reads the tool list, no tool is called and nothing is changed:
``docker cp collect.py hestia_oracle:/tmp/ && docker exec -w /code -e PYTHONPATH=/code hestia_oracle python /tmp/collect.py /tmp/requests.json``
The file holds the owner's persona settings: it stays on his computers.
"""
import json
import os
import sys

from core.services import prompt_config
from hestia_common.mcp_client import MCPClient, as_command

ALWAYS = {"agenda_assistant_add", "routine_create", "ask_user", "module_manual", "file_move", "file_undo"}


def main(target: str) -> None:
    hub = os.getenv("HUB_API_URL", "http://hestia_hub:19001/api")
    tools = []
    for cmd in map(as_command, MCPClient(hub, client="oracle").list_tools()):
        name = cmd.get("command")
        if not name:
            continue
        schema = cmd.get("input_schema")
        if not (isinstance(schema, dict) and isinstance(schema.get("properties"), dict)):
            args = cmd.get("arguments_schema") or {}
            schema = {"type": "object",
                      "properties": {k: {"type": str(v.get("type", "string")), "description": str(v.get("description", k))}
                                     for k, v in args.items()},
                      "required": [k for k, v in args.items() if dict(v).get("required")]}
        tools.append({"name": name, "description": cmd.get("description") or name, "parameters": schema,
                      "service": str(cmd.get("service") or "").lower(), "always": name in ALWAYS})
    out = {"identity": prompt_config.system_identity(),
           "preamble": prompt_config.prompt("agent_loop_system_preamble_compact", tools_list="@@TOOLS@@"),
           "tools": tools}
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print(f"tools={len(tools)} services={len({t['service'] for t in tools})} identity_chars={len(out['identity'])}")


if __name__ == "__main__":
    main(sys.argv[1])
