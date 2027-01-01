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
PAIRED = "a751eeba56528637ea425cf6afcdbcdc30ca5d4247f5ca6868aa7b294ebfc8b3"
APPLICATION = "8ca923a6aa30def09c0516a065d686d122c9c49b812be2ce3ea5d7f5f7a60985"
PRE_RELEASE = "9fd6ec7319da24c797f687ac59c6d349c5ba8f6f09e5ea9e9bfd93025739c655"
V08 = "9de7d2717f60e2b80cca5a55ce1b5dd27b6a9ea7708bd42b4e4427283fdcd48e"
V09 = "ebb5eca5f404ff7f840f1c1bf8cb784edc59425d472b2e6c694b18340b144cc6"
ARCHIVES = {V09: "d346425312b491e9f7a0e47ac62511d8c92dd58fd86d05e17c9294121154f6a0",
            V08: "77a8dc44be20af0b2496dcc072a87a7e0e9ab7ff4e5f94b7d0770c1b5c9cb21d",
            PRE_RELEASE: "27ca70a4109cb20f1af361d3ff1c9b4c7b5ae40f9e260d136ba5fe666a05dbc5",
            APPLICATION: "3f6d5a575ee3e9437c180324d89739044e8c1f59ed517f4ae3ab0cc1ad5510f7",
            PAIRED: "669025c781b0d523602025fe02f39f24ec01001714c696044b14ac2cdd5968fb",
            ORIGINAL: "dd0a8ade623adee95ce5c27cae276b651aa1148871ec25703a78e970d6529306"}
# The paired archive redacts a personal name in a comment. Keep the legacy
# enrollment ID and verify the sanitized source against its own digest.
SOURCE_DIGESTS = {PAIRED: "265a6f38dbb409ffa25217fac48b6c97007cb11af069277af7aa032ed19f02fc"}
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
    model_digest = sha256()
    with ZipFile(path) as archive:
        files = PINNED_FILES
        if version in (PAIRED, APPLICATION, PRE_RELEASE, V08, V09):
            files += ("providers.py", "policy_archive.py", "opponent_features.py",
                      "opponent_models.py", "opponent_forecast.py")
        for name in files:
            source = archive.read(f"{prefix}/{name}")
            digest.update(source)
            if name.startswith("opponent_"):
                model_digest.update(source)
    if digest.hexdigest() != SOURCE_DIGESTS.get(version, version):
        raise DataError("Archived source does not match the cohort digest")
    namespace = "_pickem_policy_" + version
    package = ModuleType(namespace)
    package.__path__ = [str(path) + "/" + prefix]
    sys.modules[namespace] = package
    module = import_module(namespace + ".strategy")
    # The original function reads adjacent files with Path. The digest above used
    # those same bytes in their zip container, where Path cannot open them.
    module.implementation_version = lambda: version
    if version in (PAIRED, APPLICATION, PRE_RELEASE, V08, V09):
        forecast = import_module(namespace + ".opponent_forecast")
        forecast.model_digest = model_digest.hexdigest
    return module
