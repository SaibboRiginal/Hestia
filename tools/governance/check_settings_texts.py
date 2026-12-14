"""Settings read well (docs/work/2026-12-14-settings-cleanup, step 1).

Every setting a module declares with ``settings_client.setting(...)`` is read by the owner in Settings. This gate reads
the declarations (no imports, AST only) and checks the texts people read — label, help, group, unit, option labels,
slider ends:

- each has its Italian translation in ``hestia_common/locales/it/messages.json`` (Themis translates them at the edge);
- none names a module, in English or in Italian (people read «the assistant», «development», never Athena/Forge…);
- a base setting (not advanced) has a help line saying what changes for the owner.

    python tools/governance/check_settings_texts.py
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "Hestia-Shared" / "hestia_common" / "locales" / "it" / "messages.json"
NAMES = ["Aphrodite", "Apollo", "Argus", "Athena", "Calliope", "Chronos", "Demeter", "Hecate", "Hephaestus", "Hera",
         "Hercules", "Hermes", "Hygieia", "Iris", "Kairos", "Lares", "Metis", "Oracle", "Plutus", "Psyche", "Scout",
         "Themis", "Forge"]
# In Italian these are not words, so they are module names there too.
NAMES_IT = NAMES + ["Archive", "Echo", "Atlas", "Hub"]
WORD = re.compile(r"\b(" + "|".join(NAMES) + r")\b")
WORD_IT = re.compile(r"\b(" + "|".join(NAMES_IT) + r")\b")
_WORDS = re.compile(r"[A-Za-z]{2,}")
TYPES = {"bool", "int", "float", "string", "text", "enum", "list", "object", "time", "duration", "model"}


_NAMES: dict[str, str] = {}     # module-level ``_GROUP = "Text"`` constants of the file being read
_LISTS: dict[str, ast.AST] = {}  # module-level ``_OPTIONS = [(value, "Label"), …]`` of the file being read


def _const(node) -> str | None:
    if isinstance(node, ast.BoolOp) and node.values:      # help=help or "default": the default is what people read
        node = node.values[-1]
    if isinstance(node, ast.Name):
        return _NAMES.get(node.id)
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def declarations():
    """(path, line, key, advanced, {field: text}) of every ``setting(...)`` call with a literal key."""
    files = [*ROOT.glob("Hestia-*/app/**/*.py"), *ROOT.glob("Hestia-*/src/**/*.py"),
             *ROOT.glob("Hestia-Shared/hestia_common/**/*.py")]
    for path in sorted(files):
        if "/tests/" in path.as_posix():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "setting(" not in text:          # no declaration here (and newer syntax than the CI Python is not our job)
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, UnicodeDecodeError) as e:
            yield path, getattr(e, "lineno", 0) or 0, "(file does not parse)", False, {"help": ""}
            continue
        _NAMES.clear()
        _NAMES.update({t.id: a.value.value for a in tree.body if isinstance(a, ast.Assign)
                       and isinstance(a.value, ast.Constant) and isinstance(a.value.value, str)
                       for t in a.targets if isinstance(t, ast.Name)})
        _LISTS.clear()
        _LISTS.update({t.id: a.value for a in tree.body if isinstance(a, ast.Assign)
                       and isinstance(a.value, (ast.List, ast.Tuple)) for t in a.targets if isinstance(t, ast.Name)})
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and (getattr(n.func, "id", "") == "setting"
                                                  or getattr(n.func, "attr", "") == "setting")):
                continue
            # setting(key, label, type, default…): the key may be a literal or a constant name.
            if len(n.args) < 3 or _const(n.args[2]) not in TYPES:
                continue
            key = getattr(n.args[0], "id", None) or _const(n.args[0]) or getattr(n.args[0], "attr", "?")
            kw = {k.arg: k.value for k in n.keywords if k.arg}
            texts: dict[str, str] = {}
            if _const(n.args[1]):
                texts["label"] = _const(n.args[1])
            for name in ("help", "group", "unit"):
                if name in kw and _const(kw[name]):
                    texts[name] = _const(kw[name])
            opts = kw.get("options")
            if isinstance(opts, ast.Name):
                opts = _LISTS.get(opts.id)
            for i, opt in enumerate(getattr(opts, "elts", []) or []):
                if isinstance(opt, ast.Tuple) and len(opt.elts) == 2 and _const(opt.elts[1]):
                    texts[f"option {i}"] = _const(opt.elts[1])
            for i, end in enumerate(getattr(kw.get("ends"), "elts", []) or []):
                if _const(end):
                    texts[f"end {i}"] = _const(end)
            adv = kw.get("advanced")
            advanced = isinstance(adv, ast.Constant) and adv.value is True
            yield path, n.lineno, key, advanced, texts


def main() -> int:
    it = json.loads(CATALOG.read_text(encoding="utf-8"))
    missing, names, nohelp = [], [], []
    for path, line, key, advanced, texts in declarations():
        where = f"{path.relative_to(ROOT)}:{line} {key}"
        for field, text in texts.items():
            if not _WORDS.search(re.sub(r"\{[^{}]*\}", "", text)):
                continue
            if text not in it:
                missing.append(f"{where} {field}: «{text[:70]}»")
            hit = WORD.search(text) or WORD_IT.search(it.get(text, ""))
            if hit:
                names.append(f"{where} {field}: names {hit.group(1)}")
        if not advanced and not texts.get("help", "").strip():
            nohelp.append(where)
    bad = False
    for title, rows in (("texts without Italian", missing), ("texts naming a module", names),
                        ("base settings without help", nohelp)):
        if rows:
            bad = True
            print(f"check_settings_texts: {len(rows)} {title}:")
            print("\n".join(f"- {r}" for r in rows))
    if bad:
        print("Settings texts are English with Italian in the catalog, never name a module (say «the assistant», "
              "«development»…), and a base setting says in one line what it changes (docs/LANGUAGES.md).")
        return 1
    print("check_settings_texts: every setting text is translated, names no module, base settings have help")
    return 0


if __name__ == "__main__":
    sys.exit(main())
