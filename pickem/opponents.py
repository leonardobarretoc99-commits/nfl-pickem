"""Partially pooled estimates for side choices, non-submission and future accuracy."""
from dataclasses import dataclass

import numpy as np


def logit(p):
    p = np.clip(p, 0.01, 0.99)
    return np.log(p / (1 - p))


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


@dataclass
class Field:
    pids: list
    submitted: np.ndarray
    favorite: np.ndarray
    accuracy: np.ndarray
    global_favorite: float
    public_offset: float
    player_offset: np.ndarray
    games: int
    paired_public_games: int

    def choices(self, public=None):
        if public is None:
            return self.favorite.copy()
        return sigmoid(logit(public) + self.public_offset + self.player_offset)


def train(pids, weeks):
    size = len(pids)
    played = np.zeros(size)
    submitted = np.zeros(size)
    favorites = np.zeros(size)
    wins = np.zeros(size)
    graded = np.zeros(size)
    observed_public = []
    n_games = 0
    for _, group in weeks:
        for game in group:
            n_games += 1
            made = np.array([game.cells.get(pid, {}).get("team") is not None for pid in pids])
            pick_fav = np.array([game.cells.get(pid, {}).get("team") == game.favorite for pid in pids])
            present = np.array([pid in game.cells for pid in pids])
            score = np.array([game.cells.get(pid, {}).get("mark") == "correct" for pid in pids])
            played += present
            submitted += made
            favorites += pick_fav
            wins += score
            if game.status == "graded":
                graded += made
            if game.national_fav is not None and made.any():
                observed_public.append((game.national_fav, int(pick_fav.sum()), int(made.sum())))

    global_favorite = float((favorites.sum() + 12) / (submitted.sum() + 20))
    global_submission = float((submitted.sum() + 19) / (played.sum() + 20))
    p_submitted = (submitted + 24 * global_submission) / (played + 24)
    p_favorite = (favorites + 24 * global_favorite) / (submitted + 24)
    # Strong shrinkage on skill. Variation is treated as a sensitivity, not ranking evidence.
    p_correct = (wins + 45) / (graded + 90)
    # Learn a league-wide national-to-league offset from game-level residuals, with a prior
    # centered at zero. Every game receives one vote even though it yields many picks.
    offsets = [float(logit((count + 0.5) / (total + 1)) - logit(public))
               for public, count, total in observed_public]
    national_offset = sum(offsets) / (len(offsets) + 16)
    return Field(list(pids), p_submitted, p_favorite, p_correct, global_favorite,
                 national_offset, logit(p_favorite) - logit(global_favorite),
                 n_games, len(observed_public))
