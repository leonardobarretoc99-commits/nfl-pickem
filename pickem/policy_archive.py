"""Resolve immutable policy implementations packaged with the CLI."""
from functools import lru_cache
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import sys
from types import ModuleType
from zipfile import ZipFile

from .domain import DataError

ORIGINAL = "eadee289b1536b6e51d86653d493729d2f4c8b3ecc2f67072dd8c546ba1ad210"
ARCHIVES = {ORIGINAL: "dd0a8ade623adee95ce5c27cae276b651aa1148871ec25703a78e970d6529306"}
PINNED_FILES = ("strategy.py", "strategy_store.py", "decision.py", "simulate.py", "state.py",
                "store.py", "probability.py", "opponents.py", "domain.py", "yahoo.py")


@lru_cache(maxsize=None)
def archived_policy(version):
    if version not in ARCHIVES:
        raise DataError("No executable archive for this cohort's pinned implementation")
    path = Path(__file__).with_name("policy_archive") / (version + ".zip")
    if not path.is_file() or sha256(path.read_bytes()).hexdigest() != ARCHIVES[version]:
        raise DataError("Pinned policy archive is missing or failed verification")
    prefix = "_pickem_frozen"
    digest = sha256()
    with ZipFile(path) as archive:
        for name in PINNED_FILES:
            digest.update(archive.read(f"{prefix}/{name}"))
    if digest.hexdigest() != version:
        raise DataError("Archived source does not match the cohort digest")
    namespace = "_pickem_policy_" + version
    package = ModuleType(namespace)
    package.__path__ = [str(path) + "/" + prefix]
    sys.modules[namespace] = package
    module = import_module(namespace + ".strategy")
    # The original function reads adjacent files with Path. The digest above used
    # those same bytes in their zip container, where Path cannot open them.
    module.implementation_version = lambda: version
    return module
