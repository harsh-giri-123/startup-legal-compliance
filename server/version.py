"""Which version of the application is this, where is it running, and how was it built.

One authoritative source: release.json at the repository root says which release this code is. Facts that only exist at
deployment time are layered on top, in this order (later wins):

    release.json            version, release name, release date, application name (committed with the code)
    build-info.json         optional, git-ignored, written at deploy time (by hand today, by Jenkins later)
    environment variables   LOT_ENVIRONMENT, LOT_BUILD_NUMBER, LOT_COMMIT_HASH, LOT_BUILD_TIME

Nothing here depends on Jenkins or git being present. Read once at start-up: a new version is a new deployment and a restart.
"""
from __future__ import annotations

import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELEASE_FILE = os.path.join(ROOT, "release.json")
BUILD_FILE = os.path.join(ROOT, "build-info.json")

SEMVER = re.compile(r"(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})")
ENVIRONMENTS = {"production": "Production", "staging": "Staging", "development": "Development", "test": "Test"}
TYPES = ("major", "minor", "patch")


# ---------------------------------------------------------------- semantic versions
def parse(v):
    """'1.4.8' (or 'v1.4.8') -> (1, 4, 8). Raises ValueError for anything else: no pre-release tags in release numbers;
    staging and development builds are told apart by their environment and build metadata, not by the number."""
    m = SEMVER.fullmatch(str(v or "").strip().lstrip("vV"))
    if not m:
        raise ValueError("Use MAJOR.MINOR.PATCH, for example 1.4.8.")
    return tuple(int(x) for x in m.groups())


def fmt(t):
    return "%d.%d.%d" % tuple(t)


def bump(v, kind):
    """Next version for a release type. MAJOR resets MINOR and PATCH; MINOR resets PATCH."""
    major, minor, patch = parse(v) if isinstance(v, str) else v
    if kind == "major":
        return fmt((major + 1, 0, 0))
    if kind == "minor":
        return fmt((major, minor + 1, 0))
    if kind == "patch":
        return fmt((major, minor, patch + 1))
    raise ValueError("Release type must be major, minor or patch.")


def kind_of_step(old, new):
    """The release type a step from old to new represents (old < new), or None if new is not higher.
    1.4.8 -> 1.4.9 patch, -> 1.5.0 minor, -> 2.0.0 major. A step that skips numbers keeps its type (1.4.8 -> 1.4.11 is a patch)
    but a minor or major step must reset the lower parts (1.4.8 -> 1.5.3 is not a valid step)."""
    o, n = (parse(x) if isinstance(x, str) else tuple(x) for x in (old, new))
    if n <= o:
        return None
    if n[0] != o[0]:
        return "major" if n[1] == 0 and n[2] == 0 else None
    if n[1] != o[1]:
        return "minor" if n[2] == 0 else None
    return "patch"


# ---------------------------------------------------------------- what is running here
def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _clean(v, n=80, pattern=r"[A-Za-z0-9._:+/ -]+"):
    v = str(v).strip() if v not in (None, "") else None
    return v[:n] if v and re.fullmatch(pattern, v[:n]) else None


def load(environ=None):
    env = os.environ if environ is None else environ
    rel, build = _read_json(RELEASE_FILE), _read_json(BUILD_FILE)
    try:
        version = fmt(parse(rel.get("version")))
    except ValueError:
        version = "0.0.0"                     # never crash the app over a bad file; the About page shows it as unknown
    environment = (env.get("LOT_ENVIRONMENT") or build.get("environment") or "development").strip().lower()
    if environment not in ENVIRONMENTS:
        environment = "development"
    commit = _clean(env.get("LOT_COMMIT_HASH") or build.get("commitHash"), 40, r"[0-9a-fA-F]{7,40}")
    number = _clean(env.get("LOT_BUILD_NUMBER") or build.get("buildNumber"), 40, r"[A-Za-z0-9._-]+")
    built = _clean(env.get("LOT_BUILD_TIME") or build.get("buildTime"), 40)
    return {"application": str(rel.get("application") or "Legally on Track")[:80], "version": version,
            "release_name": str(rel.get("releaseName") or "")[:120] or None, "release_date": _clean(rel.get("releaseDate"), 10, r"\d{4}-\d{2}-\d{2}"),
            "environment": environment, "environment_label": ENVIRONMENTS[environment], "is_production": environment == "production",
            "build_number": number, "commit_hash": commit.lower() if commit else None, "build_time": built}


def display(info):
    """v1.4.2 in production. Anything else says so: v1.4.2 (staging, build 57). Never mistaken for a production release."""
    s = "v" + info["version"]
    extra = [] if info["is_production"] else [info["environment_label"].lower()]
    if info.get("build_number"):
        extra.append("build " + info["build_number"])
    return s + (f" ({', '.join(extra)})" if extra else "")


CURRENT = load()
