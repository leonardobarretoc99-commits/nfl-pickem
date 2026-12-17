"""Forecast the current scoring period; the season tail uses the original field."""
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import numpy as np

from .domain import stamp
from .opponent_features import dataset, deadlines, examples_for_view, history_at
from .opponent_models import SPECS, predictions
from .opponents import train

LEGACY = "legacy"
CHALLENGER = "pooled-history"
MODEL_IDS = (LEGACY, CHALLENGER)
EXPERIMENTS = (CHALLENGER, "aggregate-recal", "pooled-team-market", "pooled-market")


@dataclass
class Forecast:
    examples: list
    blocks: list
    metadata: dict
    models: dict
    history: object

    def selections(self, name, field):
        return {ex.game.key: np.array([block[pid][name] if pid in block else 0.5 for pid in field.pids])
                for ex, block in zip(self.examples, self.blocks, strict=True)}


@lru_cache(maxsize=1)
def model_digest():
    digest = sha256()
    for name in ("opponent_features.py", "opponent_models.py", "opponent_forecast.py"):
        digest.update(Path(__file__).with_name(name).read_bytes())
    return digest.hexdigest()


@lru_cache(maxsize=4)
def training_examples(store, week, cutoff):
    return dataset(store, week - 1, "retrospective", as_of=cutoff)[0]


def build_forecast(store, view, edit, history, prices, clock, *, names=(CHALLENGER,), field=None):
    clock = stamp(clock)
    pids = tuple(sorted(view.people))
    own = store.league.my_pick_set
    if field is None:
        field = train(pids, [(item.week, item.games) for item in history])
    # A week boundary excludes newly revealed current-week picks from training.
    training = training_examples(store, view.week, clock)
    records = history_at(store, history, pids, training)
    locks = deadlines(store, view)
    games = [replace(game, national_fav=None)
             if not view.distribution or not view.distribution.get("observed_at") else game for game in edit]
    examples = examples_for_view(store, view, pids, records, prices, clock, games, locks,
                                 settled_weeks=[{kind: getattr(item, kind)["id"] for kind in
                                                 ("group", "distribution", "performance", "schedule")
                                                 if getattr(item, kind)} for item in history])
    enough = len({ex.week for ex in training}) >= 2
    blocks, models = predictions(training, examples, own, names if enough else ())
    for ex, block in zip(examples, blocks, strict=True):
        legacy = field.choices(ex.public)
        for i, pid in enumerate(field.pids):
            if pid in block:
                block[pid].update(legacy=float(legacy[i]), submission=float(field.submitted[i]))
                if not enough:
                    block[pid].update({name: float(legacy[i]) for name in names})
    metadata = {
        "version": "0.5.0/v1", "code": model_digest(), "cutoff": clock, "training_periods": sorted({ex.week for ex in training}),
        "training_games": len(training), "training_features": "archived Yahoo with incomplete pre-lock provenance",
        "training_sources": sorted({sid for ex in training for sid in ex.sources.values()}),
        "training_odds_sources": sorted({sid for ex in training for sid in ex.other["odds"]}),
        "model_specs": {name: asdict(SPECS[name]) for name in names},
        "fallback": None if enough else "legacy until two prior periods have revealed picks",
    }
    return Forecast(examples, blocks, metadata, models, records)
