"""The triage rules, checked with worked examples (no database needed)."""

from datetime import datetime, timedelta, timezone

from app.triage import RULES_VERSION, score_report

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def score(condition, minutes_ago=0, status="new", **flags):
    return score_report(condition, flags, NOW - timedelta(minutes=minutes_ago), NOW, status)


def labels(result):
    return [r.label for r in result.reasons]


def test_reasons_always_add_up_to_the_score():
    for result in [score("injured", bleeding=True), score("other"), score("sick", 200, very_young=True),
                   score("injured", 500, bleeding=True, cant_walk=True, hit_by_vehicle=True, in_danger=True)]:
        assert sum(r.points for r in result.reasons) == result.score


def test_injured_and_bleeding_is_urgent():
    result = score("injured", bleeding=True)
    assert result.score == 60
    assert result.level == "urgent"
    assert labels(result) == ["Injured", "Bleeding"]


def test_hit_by_vehicle_tips_it_to_critical():
    result = score("injured", bleeding=True, hit_by_vehicle=True)
    assert (result.score, result.level) == (75, "critical")


def test_mother_with_very_young_is_urgent():
    assert score("mother_with_young", very_young=True).level == "urgent"     # 30 + 15 = 45


def test_abandoned_young_animal_is_moderate():
    result = score("abandoned", very_young=True)
    assert (result.score, result.level) == (35, "moderate")


def test_healthy_looking_report_is_low_with_abc_note():
    result = score("other")
    assert (result.score, result.level) == (5, "low")
    assert any("ABC Rules" in label for label in labels(result))


def test_no_abc_note_when_something_is_wrong():
    assert not any("ABC" in label for label in labels(score("other", in_danger=True)))


def test_waiting_adds_five_points_per_15_minutes():
    assert score("sick", minutes_ago=14).score == 30          # not a full step yet
    assert score("sick", minutes_ago=15).score == 35
    assert score("sick", minutes_ago=47).score == 45          # 3 steps
    assert "Waiting 47 min without a rescuer" in labels(score("sick", minutes_ago=47))


def test_waiting_points_stop_at_30():
    assert score("sick", minutes_ago=600).score == 60
    assert "Waiting 10 h without a rescuer" in labels(score("sick", minutes_ago=600))


def test_no_waiting_points_once_accepted():
    assert score("sick", minutes_ago=120, status="accepted").score == 30


def test_score_is_capped_at_100():
    result = score("injured", 600, bleeding=True, cant_walk=True, hit_by_vehicle=True, in_danger=True)
    assert result.score == 100
    assert result.reasons[-1].label == "Capped at 100"


def test_rules_version_is_recorded():
    assert score("sick").rules_version == RULES_VERSION
