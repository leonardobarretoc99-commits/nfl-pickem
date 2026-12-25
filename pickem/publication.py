"""Replace complete profile presentations under the existing writer lock."""
from contextlib import suppress
import json
import os
import re
from uuid import uuid4

from . import dashboard, markdown
from .domain import DataError
from .update import atomic_write

MONITOR = {"opponents-tables.md", "opponents-graphs.html", "opponents.csv"}


def publish(root, staging, *, monitoring=False):
    """Swap one relative link. Never recurse through a previous publication."""
    root.mkdir(parents=True, exist_ok=True)
    latest = root / "latest"
    previous = None
    if latest.is_symlink():
        name = os.readlink(latest)
        if not re.fullmatch(r"\.presentation-[a-f0-9]{32}", name) or (root / name).is_symlink():
            raise DataError("Unrecognized latest report link")
        previous = root / name
    elif latest.exists():
        raise DataError("Move the existing latest directory before publishing")
    generation = root / (".presentation-" + uuid4().hex)
    link = root / (".next-" + uuid4().hex)
    generation.mkdir(mode=0o700)
    old = []
    try:
        if previous and previous.exists():
            manifest = previous / ".files"
            if manifest.is_symlink() or not manifest.is_file():
                raise DataError("Missing presentation manifest")
            for name in manifest.read_text().splitlines():
                if not re.fullmatch(r"[a-z0-9-]+\.(html|md|csv|txt)", name):
                    raise DataError("Unexpected presentation filename")
                path = previous / name
                if path.is_file() and not path.is_symlink():
                    old.append(path)
                    if (name in MONITOR) != monitoring:
                        os.link(path, generation / name)
        for path in staging.iterdir():
            if path.is_symlink() or not path.is_file():
                raise DataError("Unexpected staged presentation")
            os.link(path, generation / path.name)
        atomic_write(generation / ".files", "\n".join(sorted(p.name for p in generation.iterdir())))
        link.symlink_to(generation.name)
        os.replace(link, latest)
    except BaseException:
        link.unlink(missing_ok=True)
        if not latest.is_symlink() or os.readlink(latest) != generation.name:
            for path in generation.iterdir():
                path.unlink()
            generation.rmdir()
        raise
    if previous:
        with suppress(OSError):
            for path in old:
                path.unlink()
            (previous / ".files").unlink()
            previous.rmdir()


def cleanup(profile, db, apply):
    """Only direct, regenerable files of known historical revisions."""
    if profile.reports.is_symlink():
        raise DataError("Cleanup requires a local report directory")
    for revision, raw in db.execute("SELECT id,data FROM reports ORDER BY id"):
        directory = profile.reports / str(revision)
        if directory.is_symlink() or not directory.is_dir():
            continue
        saved = json.loads(raw).get("markdown")
        if not saved or "reports" not in saved:
            print(f"Keep revision {revision} (incomplete archive)")
            continue
        names = {key + ".html" for key in dashboard.PAGES}
        sections = list(markdown.sections(saved["cohorts"], editable=True))
        names.update(key + ".md" for key, *_ in sections if saved["reports"].get(key))
        if all(saved["reports"].get(key) for key, *_ in sections):
            names.add("analysis.md")
        for name in sorted(names):
            path = directory / name
            if path.is_file() and not path.is_symlink():
                print("Remove" if apply else "Would remove", path)
                if apply:
                    path.unlink()
