"""Reject documents holding excluded data: ``python -m kotr_progress.privacy FILE``.

A denylist: new fields, dates and ride names pass. Problems give the JSON path
and the rule broken, never the offending value.
"""

import argparse
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

# Forbidden anywhere inside a key, ignoring case.
KEY_SUBSTRINGS = (
    "latlng",
    "latitude",
    "longitude",
    "polyline",
    "coordinates",
    "start_time",
    "start_date",  # also covers start_date_local
    "timestamp",
    "weight",
    "athlete_id",
    "email",
    "api_key",
)
# Too short to match as substrings ("plateau"), so only as whole "_" tokens.
KEY_TOKENS = {"lat", "lng"}
ENV_SECRETS = ("INTERVALS_ATHLETE_ID", "INTERVALS_API_KEY")

_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{24,}")


def validate(obj: object) -> list[str]:
    """Return the problems found in a JSON-like object; empty means it is fine."""
    secrets = {os.environ[name] for name in ENV_SECRETS if os.environ.get(name)}
    problems: list[str] = []
    _check(obj, "$", False, secrets, problems)
    return problems


def _check(value: object, path: str, is_name: bool, secrets: set, problems: list) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).lower()
            child = f"{path}.{key}"
            if _forbidden_key(lowered):
                problems.append(f"{child}: forbidden key")
            _check(item, child, lowered == "name", secrets, problems)
    elif isinstance(value, (list, tuple)):
        if _is_coordinate_pair(value):
            problems.append(f"{path}: looks like a coordinate pair")
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]", False, secrets, problems)
    else:
        # Ride names are free text: only emails and our own secrets are refused.
        free_text = is_name and isinstance(value, str)
        if isinstance(value, str):
            if not free_text and _TIMESTAMP.search(value):
                problems.append(f"{path}: timestamp with a time of day")
            if _EMAIL.search(value):
                problems.append(f"{path}: email address")
            if not free_text and any(_looks_secret(t) for t in _TOKEN.findall(value)):
                problems.append(f"{path}: looks like an API key or secret")
        if free_text:
            if any(secret in value for secret in secrets):
                problems.append(f"{path}: contains the athlete id or API key")
        elif value is not None and str(value) in secrets:
            problems.append(f"{path}: equals the athlete id or API key")


def _forbidden_key(key: str) -> bool:
    return any(part in key for part in KEY_SUBSTRINGS) or not KEY_TOKENS.isdisjoint(
        key.split("_")
    )


def _looks_secret(token: str) -> bool:
    return any(c.isalpha() for c in token) and any(c.isdigit() for c in token)


def _is_coordinate_pair(value: list | tuple) -> bool:
    if len(value) != 2 or not all(isinstance(n, float) for n in value):
        return False
    first, second = value
    return (
        -90 <= first <= 90
        and -180 <= second <= 180
        and all(Decimal(repr(float(n))).as_tuple().exponent <= -4 for n in value)
    )


def validate_file(path: Path) -> list[str]:
    """``validate`` for a JSON file; an unreadable file is a problem too."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        # The type only: a decoding error could quote the file.
        return [f"{path}: cannot read JSON ({type(error).__name__})"]
    return validate(document)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m kotr_progress.privacy")
    parser.add_argument("path", type=Path)
    problems = validate_file(parser.parse_args(argv).path)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
