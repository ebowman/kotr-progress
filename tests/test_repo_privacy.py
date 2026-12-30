import subprocess
from pathlib import Path

import pytest

from kotr_progress import build, config, privacy, sample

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


# The published files were built with the real config, whose links the check excuses.
@pytest.mark.live_config
def test_published_json_passes_the_guard():
    problems = {
        str(path.relative_to(ROOT)): found
        for folder in ("data", "site")
        for path in sorted((ROOT / folder).rglob("*.json"))
        if (found := privacy.validate_file(path))
    }
    assert problems == {}


def test_a_long_link_passes_only_under_the_config_that_published_it(monkeypatch, tmp_path):
    # Why the test above is live_config: under another config the same file fails.
    link = "https://www.justgiving.com/page/sam-sample-rides-the-hills-2028"
    original = config.PAGE
    path = tmp_path / "progress.json"
    monkeypatch.setattr(config, "PAGE", {**original, "fundraising_url": link})
    build.write_json(sample.document(), path)
    assert privacy.validate_file(path) == []

    monkeypatch.setattr(config, "PAGE", original)
    assert privacy.validate_file(path) == [
        "$.page.fundraising_url: looks like an API key or secret"
    ]


def test_the_published_json_check_uses_the_live_config():
    marks = getattr(test_published_json_passes_the_guard, "pytestmark", [])
    assert "live_config" in [mark.name for mark in marks], (
        "test_published_json_passes_the_guard must be marked live_config: published files "
        "must be validated under the config that produced them"
    )
