"""The front end files both sites share are the same in both repos. After changing one, run scripts/share_ui.py."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_shared_files_match():
    spec = importlib.util.spec_from_file_location("share_ui", ROOT / "scripts/share_ui.py")
    share = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(share)
    want = json.loads((ROOT / "tests/shared_ui.json").read_text())
    assert share.hashes(ROOT) == want, "a shared file changed: run scripts/share_ui.py with both repos side by side"
