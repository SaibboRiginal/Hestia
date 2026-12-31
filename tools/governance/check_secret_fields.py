"""A password, a key or a token is typed in the one shared field, and no page empties it.

What the owner pasted stays there as dots, whether it was saved or refused. The field is ``<hxk-secret>`` in the pages
of the modules (webui-sdk ``kit/secret.ts``; ``<hxk-field type="password">`` is the same one) and ``<hx-secret>`` in the
site (``ui/secret.component.ts``). This gate stops:

* a password input written by hand anywhere else;
* a line that empties what was typed, in a file with such a field, without saying why: ``// empties: <reason>``
  (its owner pressed «Remove», another field opens, the form was answered and is gone).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHARED = {"Hestia-Shared/webui-sdk/src/kit/secret.ts", "Hestia-Shared/webui-sdk/src/kit/forms.ts",
          "Hestia-WebUI/frontend/src/app/ui/secret.component.ts"}
PLACES = ("Hestia-*/ui/src/**/*.ts", "Hestia-WebUI/frontend/src/**/*.ts", "Hestia-WebUI/frontend/src/**/*.html",
          "Hestia-WebUI/phone-app/*.html", "Hestia-WebUI/phone-app/*.js", "Hestia-Shared/webui-sdk/src/**/*.ts")
BY_HAND = re.compile(r"""<input\b(?:(?!<input)[\s\S]){0,300}?\btype\]?=["'$ {][^>]{0,60}password|\.type\s*=\s*['"]password""")
FIELD = re.compile(r"<hxk?-secret\b|type=\"password\"|type: 'password'")
SECRET = r"(?:\w*(?:key|token|secret|pass|phrase)s?|values)"
EMPTIED = re.compile(rf"(?<![\w-])(?!sent){SECRET}(?:\[[^\]]+\])?\s*(?:=\s*|:\s*|\.set\()(?:''|\"\"|\{{\}})(?!\w)|{SECRET} = \{{ \.\.\.[^}}]*: ''", re.I)
DECLARED = re.compile(r"^\s*(?:private |readonly |declare |static )*\w+(?:\s*:[^=]+)?\s*=\s*(?:''|\"\"|\{\})\s*;|constructor|signal\(")
SENT = re.compile(r"\bbody:\s*\{[^}]*\}")          # what is sent to the server, not what the field holds


def faults(path: str, text: str) -> list[str]:
    out = []
    if path not in SHARED:
        out += [f"{path}:{text[:m.start()].count(chr(10)) + 1}: password input written by hand, use the shared secret field"
                for m in BY_HAND.finditer(text)]
        if FIELD.search(text):
            for i, line in enumerate(text.splitlines(), 1):
                if "// empties:" in line or DECLARED.search(line):
                    continue
                if EMPTIED.search(SENT.sub("", line)):
                    out.append(f"{path}:{i}: empties what was typed, say why with «// empties: …» or leave it there")
    return out


def main() -> int:
    found, files = [], 0
    for pattern in PLACES:
        for file in sorted(ROOT.glob(pattern)):
            if "node_modules" in file.parts or file.name.endswith(".spec.ts"):
                continue
            files += 1
            found += faults(file.relative_to(ROOT).as_posix(), file.read_text(encoding="utf-8"))
    if found:
        print("check_secret_fields FAILED")
        print("\n".join(f"- {f}" for f in found))
        return 1
    print(f"check_secret_fields PASSED: {files} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
