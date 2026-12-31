#!/usr/bin/env python3
"""Every button that changes page lands on a page that exists.

In 1.2.0 «Link Google» of the Email page opened «Page not found» (``host.navigate('/connections')`` stays inside the
module). Read from the source, no build:

* ``host.navigate('<page>', …, '<module>')`` / ``host.link`` / ``host.side`` in a module's UI → a ``page("<id>")`` of
  that module (its own when none is given); a page of the WebUI itself is never reached this way;
* ``host.openConnection('<module>.<id>')`` → a connector with that id in that module;
* ``routerLink`` / ``navigate([...])`` / ``navigateByUrl`` in the WebUI → a route, or ``/p/<module>/<page>``.

An address built only at runtime (a variable) is not judged.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "Hestia-WebUI" / "frontend" / "src" / "app"
CALL = re.compile(r"\b(?:navigate|link)\(\s*(['\"`])([^'\"`$]*)\1(\s*\+)?")
OTHER = re.compile(r",\s*'([a-z][a-z_]+)'\s*\)$")


def python_files(folder: Path) -> list[Path]:
    return [p for p in folder.rglob("*.py") if "tests" not in p.parts and "node_modules" not in p.parts]


def module_pages() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    pages: dict[str, set[str]] = {}
    connectors: dict[str, set[str]] = {}
    for folder in sorted(ROOT.glob("Hestia-*")):
        name = folder.name.removeprefix("Hestia-").lower()
        for p in python_files(folder):
            text = p.read_text(encoding="utf-8")
            pages.setdefault(name, set()).update(re.findall(r'\b(?:plugin_)?page\("([a-z][^"]*)"', text))
            for block in re.findall(r"\*\(page\(id_.*?for id_.*?in \((.*?)\)\)", text, re.S):
                pages[name].update(re.findall(r'\(\s*"([a-z][^"]*)"', block))
            connectors.setdefault(name, set()).update(
                m for m in re.findall(r'^\s+id(?:,[^=\n]*)?\s*=\s*"([a-z0-9_]+)"', text, re.M))
    return pages, connectors


def call_text(text: str, start: int) -> str:
    """The whole call from its name to the closing parenthesis."""
    depth = 0
    for i in range(text.index("(", start), min(len(text), start + 400)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if not depth:
            return text[start:i + 1]
    return text[start:start + 400]


def known(page: str, pages: set[str], more: bool) -> bool:
    page = page.split("?")[0]
    if more:                                   # 'houses/' + id
        return any(p.startswith(page) and "/:" in p for p in pages)
    return page in pages or any(re.fullmatch(re.sub(r":[a-z_]+", "[^/]+", p), page) for p in pages if ":" in p)


def main() -> int:
    pages, connectors = module_pages()
    wrong: list[str] = []
    checked = 0

    def at(path: Path, text: str, pos: int) -> str:
        return f"{path.relative_to(ROOT)}:{text.count(chr(10), 0, pos) + 1}"

    for ui in sorted(ROOT.glob("Hestia-*/ui/src")):
        own = ui.parents[1].name.removeprefix("Hestia-").lower()
        for path in ui.rglob("*.ts"):
            text = path.read_text(encoding="utf-8")
            for m in CALL.finditer(text):
                if "host" not in text[max(0, m.start() - 12):m.start()]:
                    continue
                checked += 1
                other = OTHER.search(call_text(text, m.start()))
                module = other.group(1) if other else own
                if m.group(2).startswith("/") or not known(m.group(2), pages.get(module, set()), bool(m.group(3))):
                    wrong.append(f"{at(path, text, m.start())}: page «{m.group(2)}» does not exist in {module}")
            for m in re.finditer(r"openConnection\('([a-z0-9_.]+)'", text):
                checked += 1
                module, _, cid = m.group(1).rpartition(".")
                if cid not in connectors.get(module or own, set()):
                    wrong.append(f"{at(path, text, m.start())}: connection «{m.group(1)}» does not exist")

    routes = set(re.findall(r"path: '([^']*)'", (WEB / "app.routes.ts").read_text(encoding="utf-8")))
    routes |= set(re.findall(r"path: '([^']*)'", (WEB / "app.modules.ts").read_text(encoding="utf-8")))
    found = re.compile(r"routerLink=\"(/[^\"{]*)\"|navigateByUrl\('(/[^']*)'\)|navigate\(\['(/[^']*)'\]|\[routerLink\]=\"\['(/[^']*)'\]\"")
    for path in WEB.rglob("*.ts"):
        text = path.read_text(encoding="utf-8")
        for m in found.finditer(text):
            to = next(g for g in m.groups() if g).split("?")[0].strip("/")
            checked += 1
            if to.startswith("p/"):
                _, module, page = to.split("/", 2)
                ok = to in routes or known(page, pages.get(module, set()), False)
            else:
                ok = known(to, routes, False)
            if not ok:
                wrong.append(f"{at(path, text, m.start())}: «/{to}» is not a page")
    if wrong:
        print(f"check_page_links: {len(wrong)} buttons that land nowhere:\n- " + "\n- ".join(wrong))
        return 1
    print(f"check_page_links: PASSED ({checked} links)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
