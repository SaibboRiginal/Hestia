"""Step 2 of the model bench: the same Italian requests to whatever model the local server has loaded.

``python bench.py requests.json http://127.0.0.1:8080/v1 results.json [--rounds 2] [--effort none|low|medium|high]``
A key, if the server wants one, is read from the variable BENCH_KEY (never an argument). Standard library only.
No tool is ever executed: only the model's choice is read. Prints one line per request and a summary.
"""
import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

NONE = "none"
# requests_it.json: what is asked, the modules whose tools travel with it, the accepted tools, a pattern for the arguments;
# «list» = a tool result with many entries that the final answer must name one by one.
CASES = Path(__file__).with_name("requests_it.json")


def post(url: str, body: dict, timeout: int) -> dict:
    headers = {"Content-Type": "application/json"}
    if os.getenv("BENCH_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["BENCH_KEY"]
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read()[:300]!r}") from exc


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("requests"); ap.add_argument("url"); ap.add_argument("results")
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--effort", default="none")
    ap.add_argument("--model", default="local")
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args()
    with open(a.requests, encoding="utf-8") as fh:
        sent = json.load(fh)
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    known = {t["name"] for t in sent["tools"]}
    base = {"model": a.model, "reasoning_effort": a.effort, "max_tokens": 1500 if a.effort == "none" else 5000}
    if a.effort == "none":
        base["chat_template_kwargs"] = {"enable_thinking": False}
    rows = []

    def prompt(services: set) -> tuple:
        tools = sorted((t for t in sent["tools"] if t["service"].split("_")[-1] in services or t["always"]), key=lambda t: t["name"])
        listing = "\n".join(f"- {t['name']}: {t['description'][:120]}" for t in tools)
        system = sent["identity"] + "\n\n" + sent["preamble"].replace("@@TOOLS@@", listing)
        return system, [{"type": "function", "function": {k: t[k] for k in ("name", "description", "parameters")}} for t in tools]

    def run(kind: str, text: str, body: dict, judge) -> None:
        start = time.monotonic()
        row = {"kind": kind, "request": text}
        try:
            data = post(a.url, {**base, **body}, a.timeout)
            msg = data["choices"][0]["message"]
            usage = data.get("usage") or {}
            row.update(seconds=round(time.monotonic() - start, 1), prompt_tokens=usage.get("prompt_tokens"),
                       cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                       output_tokens=usage.get("completion_tokens"), timings=data.get("timings"),
                       calls=[c["function"] for c in msg.get("tool_calls") or []], text=(msg.get("content") or "")[:2500])
            row["why"] = judge(row)
        except Exception as exc:
            row.update(seconds=round(time.monotonic() - start, 1), why=f"error: {str(exc)[:300]}")
        row["ok"] = not row["why"]
        rows.append(row)
        print(f"{'OK ' if row['ok'] else 'KO '} {row['seconds']:>6}s in={row.get('prompt_tokens')} cached={row.get('cached')} "
              f"out={row.get('output_tokens')} | {text[:48]} -> {[c['name'] for c in row.get('calls', [])]} {row['why']}", flush=True)
        with open(a.results, "w", encoding="utf-8") as fh:
            json.dump({"model": a.model, "effort": a.effort, "rows": rows}, fh, ensure_ascii=False, indent=1)

    for _ in range(a.rounds):
        for case in cases["requests"]:
            text, pattern = case["text"], case["arguments"]
            system, tools = prompt(set(case["services"]))
            want = set(case["accepted"])
            if not want & (known | {NONE, "ask_user"}):
                print("--  skipped, tool not installed:", text)
                continue

            def judge(row, want=want, pattern=pattern):
                if not row["calls"]:
                    if re.search(r"<tool_call|<function|\{\"name\"", row["text"]):
                        return "call written as text"
                    return "" if NONE in want else "no tool called"
                offered = {t["function"]["name"] for t in tools}
                for c in row["calls"]:
                    if c["name"] not in offered:
                        return f"invented tool {c['name']}"
                    try:
                        args = json.loads(c.get("arguments") or "{}")
                    except ValueError:
                        return "arguments are not JSON"
                    schema = next(t["function"]["parameters"] for t in tools if t["function"]["name"] == c["name"])
                    missing = [k for k in schema.get("required") or [] if k not in args]
                    unknown = [k for k in args if k not in (schema.get("properties") or {})]
                    if missing or unknown:
                        return f"arguments missing={missing} unknown={unknown}"
                hit = [c for c in row["calls"] if c["name"] in want]
                if not hit:
                    return "wrong tool"
                if pattern and not any(re.search(pattern, c.get("arguments") or "") for c in hit):
                    return "right tool, wrong values"
                return ""
            now = "CURRENT TIME: Thursday 31 December 2026, 14:30\n"
            run("tool", text, {"tools": tools, "messages": [{"role": "system", "content": system},
                                                               {"role": "user", "content": f"{now}USER: {text}"}]}, judge)

        system, _ = prompt({"scout"})
        listing = cases["list"]

        def whole_list(row):
            text = row["text"]
            lost = [n for n in listing["must_name"] if n.lower() not in text.lower()]
            if lost:
                return f"{len(lost)} entries of {len(listing['must_name'])} left out"
            return "raw JSON shown" if '"price"' in text else ""
        done = json.dumps(listing["result"], ensure_ascii=False)
        run("answer", listing["request"], {"messages": [{"role": "system", "content": system}, {
            "role": "user", "content": f"USER: {listing['request']}\n[TOOL]: [{listing['tool']}] → ✅ {done}\n"
                                       "Give the final answer to the owner now."}]}, whole_list)

    good = sum(r["ok"] for r in rows)
    times = sorted(r["seconds"] for r in rows)
    print(f"SUMMARY model={a.model} effort={a.effort} ok={good}/{len(rows)} median={times[len(times) // 2]}s max={times[-1]}s")


if __name__ == "__main__":
    main()
