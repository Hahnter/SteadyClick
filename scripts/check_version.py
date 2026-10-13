"""Reject a release whose tag and Windows/application metadata disagree."""
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steadyclick import __version__

version = tuple(map(int, __version__.split("."))) + (0,)
info = Path("version_info.txt").read_text()
for key in ("filevers", "prodvers"):
    found = re.search(rf"{key}=\(([^)]+)\)", info)
    assert found and tuple(map(int, found.group(1).split(","))) == version, key
for key in ("FileVersion", "ProductVersion"):
    assert f"StringStruct('{key}', '{__version__}')" in info, key
if len(sys.argv) > 1:
    assert sys.argv[1] == f"v{__version__}", "Tag differs from app version"
assert f"## {__version__}" in Path("CHANGELOG.md").read_text()
print(f"Version metadata agrees: {__version__}")
