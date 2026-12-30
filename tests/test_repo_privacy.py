import subprocess
from pathlib import Path

from kotr_progress import privacy

ROOT = Path(__file__).parent.parent
RAW_SUFFIXES = {".fit", ".gpx", ".tcx"}


def test_no_raw_activity_or_env_files():
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    paths = [Path(name) for name in listed.split("\0") if name]
    assert paths
    bad = [str(p) for p in paths if p.suffix.lower() in RAW_SUFFIXES or p.name == ".env"]
    assert bad == []


def test_published_json_passes_the_guard():
    problems = {
        str(path.relative_to(ROOT)): found
        for folder in ("data", "site")
        for path in sorted((ROOT / folder).rglob("*.json"))
        if (found := privacy.validate_file(path))
    }
    assert problems == {}
