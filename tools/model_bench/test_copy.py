"""A second Hestia next to the real one, with made-up data only, to try a model in whole conversations.

``python tools/model_bench/test_copy.py up [--llm http://host.docker.internal:47832/v1]`` · ``down`` · ``ports``
Run it in a separate checkout: the modules keep their files under it. The copy has its own project, network, volumes and
ports (the usual ones + 10000, this computer only). It never gets the Docker socket, so it cannot touch other containers, and
starts without Telegram. The tunnel is a stand-in that is always on. ``--llm`` puts that server first in the lists that
answer the owner; background work and the memory search stay on the fake model, so that only the chat is measured.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import cloud_test  # noqa: E402  the .env files of a test stack
PROJECT, SHIFT = "hestia-try", 10000
OUT = ROOT / ".cloud-test" / "try"
TUNNEL = "https://made-up-words-here.trycloudflare.com"
LEFT_OUT = {"telegram", "swagger"}


def http(method: str, url: str, body=None, timeout: int = 60):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")[:500]
    except (OSError, ValueError) as exc:
        return 0, str(exc)[:300]


def write_compose() -> Path:
    """The whole stack as compose reads it, with the names, ports and mounts of a copy."""
    OUT.mkdir(parents=True, exist_ok=True)
    cloud_test.prepare_env()
    done = subprocess.run(["docker", "compose", "-f", "docker-compose.global.yml", "-f", "docker-compose.cloud-test.yml",
                           "config", "--format", "json"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    cfg = json.loads(done.stdout)
    fake = OUT / "tunnel.py"
    fake.write_text((ROOT / "Hestia-Hephaestus/app/setup/tunnel.py").read_text(encoding="utf-8") + f"""

def status(client=None):    # stand-in of the test copy
    return {{"on": True, "url": "{TUNNEL}", "phase": "ready", "app_link": "{TUNNEL}/connect", "first_time": first_time()}}
""", encoding="utf-8")
    services = {n: s for n, s in cfg["services"].items() if n not in LEFT_OUT}
    for name, svc in services.items():
        alias = svc.pop("container_name", "") or name
        svc["networks"] = {"net": {"aliases": sorted({alias, name})}}
        svc["restart"] = "no"
        svc["ports"] = [{**p, "published": str(int(p["published"]) + SHIFT), "host_ip": "127.0.0.1"}
                        for p in svc.get("ports") or [] if p.get("published")]
        svc["volumes"] = [v for v in svc.get("volumes") or [] if "docker.sock" not in str(v.get("source"))]
        svc["extra_hosts"] = ["host.docker.internal:host-gateway"]
        if isinstance(svc.get("depends_on"), dict):
            svc["depends_on"] = {k: v for k, v in svc["depends_on"].items() if k in services}
        if svc.get("build"):
            svc.pop("image", None)
    services["hephaestus"]["volumes"].append({"type": "bind", "source": str(fake), "target": "/code/app/setup/tunnel.py", "read_only": True})
    volumes = {k: {} for k in cfg.get("volumes") or {}}
    path = OUT / "compose.json"
    path.write_text(json.dumps({"name": PROJECT, "services": services, "networks": {"net": {}}, "volumes": volumes}, indent=1),
                    encoding="utf-8")
    return path


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", "-p", PROJECT, "-f", str(OUT / "compose.json"), *args], cwd=ROOT, check=True)


def use(llm: str) -> None:
    """The server under test becomes the block «strata», first and alone in the lists that answer the owner."""
    oracle, themis = "http://127.0.0.1:29004", "http://127.0.0.1:29016/api/settings/key"
    code, out = http("PUT", f"{oracle}/api/ui/models/services/strata", {"label": "Strata", "url": llm})
    print("service", code, str(out)[:200])
    # The name is only for the lists: this server answers with the model it has loaded.
    listed = http("GET", f"{oracle}/api/ui/models/list?provider=strata")[1]
    models = [m.get("id") or m.get("name") if isinstance(m, dict) else m for m in (listed.get("models") or [])] if isinstance(listed, dict) else []
    model = models[0] if models else None
    code, got = http("GET", f"{themis}/oracle.chains")
    chains = (got.get("value") or got.get("default")) if isinstance(got, dict) else None
    if not model or not chains:
        raise SystemExit(f"no model ({model}) or no lists ({code})")
    # The lists that answer the owner; what the others do is not the subject of this test.
    for name in [n for n in chains if n in ("chat", "strong")]:
        chains[name]["steps"] = [{"provider": "strata", "model": model}]
    code, out = http("PUT", f"{themis}/oracle.chains", {"value": chains, "actor": "model-bench"})
    print("lists", code, "model", model, "of", sorted(chains))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["up", "use", "down", "ports"]); ap.add_argument("--llm", default="")
    a = ap.parse_args()
    if a.what == "down":
        return compose("down", "-v")
    if a.what == "use":
        return use(a.llm)
    path = write_compose()
    services = json.loads(path.read_text(encoding="utf-8"))["services"]
    if a.what == "ports":
        return print(json.dumps({n: [p["published"] for p in s["ports"]] for n, s in services.items()}, indent=1))
    os.environ.setdefault("COMPOSE_PARALLEL_LIMIT", "4")
    compose("up", "-d", "--build")
    for _ in range(60):
        if http("GET", "http://127.0.0.1:29004/health", timeout=5)[0] == 200 and http(
                "GET", "http://127.0.0.1:29016/api/settings/key/oracle.chains", timeout=5)[0] == 200:
            break
        time.sleep(3)
    if a.llm:
        use(a.llm)


if __name__ == "__main__":
    main()
