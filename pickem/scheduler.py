"""UTC deadlines and retry windows. The caller holds the same OS lock as manual updates."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from .domain import stamp, utc
from .update import SOURCE_AGE, recent


@dataclass(frozen=True)
class Event:
    key: str
    week: int
    kind: str


def due(db, key, now, settings):
    jobs = db.execute("SELECT status,started FROM jobs WHERE event=? ORDER BY id DESC", (key,)).fetchall()
    if not jobs:
        return True
    if any(row["status"] == "ok" for row in jobs) or len(jobs) >= settings["attempts"]:
        return False
    delay = settings["retry"] * 2 ** min(6, len(jobs) - 1)
    return now >= utc(jobs[0]["started"]) + timedelta(minutes=delay)


def deadlines(store, schedule):
    result = defaultdict(set)
    for week, kickoff in store.query(
        """SELECT g.week,s.kickoff FROM schedule s JOIN games g USING(game_key)
            WHERE s.snapshot_id=? AND g.season=? AND g.week BETWEEN 1 AND ? AND s.kickoff IS NOT NULL""",
        (schedule["id"], store.league.season, store.league.periods),
    ):
        result[week].add(utc(kickoff) - timedelta(minutes=store.league.lock_minutes))
    return result


def windows(locks, now, settings, gap, enabled):
    minutes = lambda key: timedelta(minutes=settings[key])
    candidates = []
    for week, times in locks.items():
        first, last = min(times), max(times)
        if now < first - minutes("preview") or now > last + timedelta(hours=72):
            continue
        if now < first:
            kind = "reminder" if now >= first - minutes("reminder") else "preview"
            candidates.append(
                (0 if kind == "reminder" else 2, first, Event(f"{week}/{kind}/{stamp(first)}", week, kind))
            )
        else:
            for lock in times:
                if lock - minutes("reminder") <= now < lock:
                    candidates.append((0, lock, Event(f"{week}/session/{stamp(lock)}", week, "session")))
            if enabled < first and now <= first + timedelta(hours=24):
                candidates.append((1, first, Event(f"{week}/missed/{stamp(first)}", week, "missed")))
            events = [
                (t + timedelta(minutes=gap) + minutes(k), k) for t in times for k in ("reveal", "results")
            ]
            # Collapse catch-up work into the latest actual session. Never replay a past pre-lock job.
            past = [(at, k) for at, k in events if at <= now]
            if past:
                at, kind = max(past)
                candidates.append((3, at, Event(f"{week}/{kind}/{stamp(at)}", week, kind)))
    return [event for _, _, event in sorted(candidates, key=lambda x: (x[0], x[1]))]


def next_event(store, db, settings, now, enabled):
    schedule = store.latest("schedule", as_of=now)
    if not recent(schedule, now, SOURCE_AGE):
        key = f"schedule/{now.date()}"
        if due(db, key, now, settings):
            return Event(key, 0, "schedule")
    if schedule is None:
        return None
    locks = deadlines(store, schedule)
    for event in windows(locks, now, settings, store.league.lock_minutes, enabled):
        if event.kind == "missed":
            key = event.key.replace("/missed/", "/reminder/")
            if db.execute("SELECT 1 FROM jobs WHERE event=? AND status='ok'", (key,)).fetchone():
                continue
        if due(db, event.key, now, settings):
            return event
    return None
