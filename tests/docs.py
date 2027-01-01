"""Checks that docs/options.md has every flag of `vein -h` with its default, and that links in the docs lead somewhere.

Usage: python3 tests/docs.py bin/vein
"""
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parent.parent
help_text = subprocess.run([sys.argv[1], "-h", "-nc"], capture_output=True, text=True, check=True).stdout
options = (root / "docs/options.md").read_text()
wrong = []

flags = re.findall(r"^   (-.+?)(?: string(?:\[\])?| int)?  +(.*)$", help_text, re.M)
if len(flags) < 50:
    wrong.append(f"read only {len(flags)} flags from -h")
rows = {m[1]: m[0] for m in re.finditer(r"^\| (`-[^|]+`) \|.*$", options, re.M)}
for names, text in flags:
    row = rows.pop(", ".join(f"`{n}`" for n in names.split(", ")), None)
    default = re.search(r"\(default (\d+)\)$", text)
    if row is None:
        wrong.append(f"docs/options.md lacks {names}")
    elif default and not row.endswith(f"| {default[1]} |"):
        wrong.append(f"docs/options.md has another default for {names} than {default[1]}")
wrong += [f"docs/options.md has {row}, which -h lacks" for row in rows]


def anchors(page):
    text = re.sub(r"^```.*?^```", "", page.read_text(), flags=re.M | re.S)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}


for page in [root / "README.md", *(root / "docs").glob("*.md")]:
    for link in re.findall(r"\]\(([^)]+)\)|(?:src|href)=\"([^\"]+)\"", page.read_text()):
        link = link[0] or link[1]
        if re.match(r"[a-z]+:", link):
            continue
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        if not target.exists() or anchor and anchor not in anchors(target):
            wrong.append(f"{page.relative_to(root)} links to {link}, which doesn't exist")

print("\n".join(wrong) or f"ok: {len(flags)} flags and all links")
sys.exit(bool(wrong))
