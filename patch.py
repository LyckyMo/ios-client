"""Applies our name and icon to a fresh Telegram-iOS checkout: patch.py <source dir>. Stops if the source changed shape."""
import re, shutil, sys, pathlib
here = pathlib.Path(__file__).parent
src = pathlib.Path(sys.argv[1])
build = src / "Telegram/BUILD"
text = build.read_text()
text, n = re.subn(r"(<key>CFBundleDisplayName</key>\s*<string>)Telegram(</string>)", r"\1След\2", text)
assert n == 2, f"display name found {n} times, expected 2"
build.write_text(text)
icon = src / "Telegram/Telegram-iOS/Telegram.icon"
assert (icon / "icon.json").exists(), "icon folder moved"
shutil.rmtree(icon / "Assets")
(icon / "Assets").mkdir()
shutil.copy(here / "icon/Mark.svg", icon / "Assets/Mark.svg")
shutil.copy(here / "icon/icon.json", icon / "icon.json")
print("name and icon applied")
