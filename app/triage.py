"""Rule-based triage: how urgent is a report, and why.

Every point in a score comes from a named rule below, so each score can be
explained line by line. When the rules change, bump RULES_VERSION so saved
scores record which rules produced them (important for training a model later).
"""

import json
from dataclasses import asdict, dataclass
from datetime import datetime

from sqlalchemy import Connection, text

RULES_VERSION = "v1"

# Points for the animal's main condition (from the report form).
CONDITION_POINTS = {
    "injured": (40, "Injured"),
    "sick": (30, "Sick"),
    "mother_with_young": (30, "Mother with young"),
    "abandoned": (20, "Abandoned"),
    "other": (5, "Other concern"),
}

# Extra points for each yes/no question ticked on the form.
FLAG_POINTS = {
    "bleeding": (20, "Bleeding"),
    "cant_walk": (20, "Can't stand or walk"),
    "hit_by_vehicle": (15, "Hit by a vehicle"),
    "in_danger": (15, "In traffic or danger"),
    "very_young": (15, "Very young animal"),
}

# The longer nobody has accepted a report, the more urgent it becomes.
WAITING_POINTS_PER_STEP = 5
WAITING_STEP_MINUTES = 15
WAITING_MAX_POINTS = 30
STILL_WAITING = {"new", "notified"}   # statuses where nobody has accepted yet

MAX_SCORE = 100

# Lowest score for each level, checked from the top.
LEVELS = [(70, "critical"), (45, "urgent"), (25, "moderate"), (0, "low")]


@dataclass
class Reason:
    label: str
    points: int


@dataclass
class TriageResult:
    score: int
    level: str
    reasons: list[Reason]
    rules_version: str = RULES_VERSION

    def reasons_as_dicts(self) -> list[dict]:
        return [asdict(r) for r in self.reasons]


def level_for(score: int) -> str:
    return next(name for floor, name in LEVELS if score >= floor)


def score_report(
    condition: str,
    flags: dict[str, bool],
    created_at: datetime,
    now: datetime,
    status: str = "new",
) -> TriageResult:
    """Score one report. The reasons always add up to the score."""
    reasons: list[Reason] = []

    points, label = CONDITION_POINTS.get(condition, (0, "Unknown condition"))
    reasons.append(Reason(label, points))

    ticked = [name for name in FLAG_POINTS if flags.get(name)]
    for name in ticked:
        points, label = FLAG_POINTS[name]
        reasons.append(Reason(label, points))

    if status in STILL_WAITING:
        minutes = max(0, (now - created_at).total_seconds() / 60)
        steps = int(minutes // WAITING_STEP_MINUTES)
        waiting = min(steps * WAITING_POINTS_PER_STEP, WAITING_MAX_POINTS)
        if waiting:
            reasons.append(Reason(f"Waiting {format_minutes(minutes)} without a rescuer", waiting))

    # A report with no injury, illness or danger may be a healthy community animal,
    # which the ABC Rules 2023 say should stay in its area. Say so, for 0 points.
    if condition == "other" and not ticked:
        reasons.append(Reason("No injury, illness or danger reported (ABC Rules: healthy "
                              "community animals stay in their area)", 0))

    total = sum(r.points for r in reasons)
    if total > MAX_SCORE:
        reasons.append(Reason(f"Capped at {MAX_SCORE}", MAX_SCORE - total))
        total = MAX_SCORE

    return TriageResult(score=total, level=level_for(total), reasons=reasons)


def format_minutes(minutes: float) -> str:
    minutes = int(minutes)
    if minutes < 60:
        return f"{minutes} min"
    hours, mins = divmod(minutes, 60)
    return f"{hours} h {mins} min" if mins else f"{hours} h"


def save_score(conn: Connection, report_id, result: TriageResult) -> None:
    """Store a score and log it, so every score ever given is kept."""
    reasons = json.dumps(result.reasons_as_dicts())
    conn.execute(
        text("""
            insert into triage_scores (report_id, score, level, reasons, rules_version)
            values (:report_id, :score, :level, cast(:reasons as jsonb), :rules_version)
        """),
        {"report_id": report_id, "score": result.score, "level": result.level,
         "reasons": reasons, "rules_version": result.rules_version},
    )
    conn.execute(
        text("""
            insert into events (report_id, actor_type, event_type, data)
            values (:report_id, 'system', 'report_scored', cast(:data as jsonb))
        """),
        {"report_id": report_id,
         "data": json.dumps({"score": result.score, "level": result.level,
                             "reasons": result.reasons_as_dicts(),
                             "rules_version": result.rules_version})},
    )
