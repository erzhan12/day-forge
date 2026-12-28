"""Mapping a calendar date to WHOOP records (feature 0107, step 9).

Synthetic data only; an optional real-day fixture (gitignored, see
``backend/tests/fixtures/whoop/README.md``) is checked when present.
"""

import copy
import dataclasses
import datetime
import json
import zoneinfo
from pathlib import Path

import pytest
from whoop_sync import day as whoop_day
from whoop_sync import service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "whoop"
SYNTHETIC = json.loads((FIXTURES / "synthetic_2026-11-23.json").read_text())
ALMATY = zoneinfo.ZoneInfo("Asia/Almaty")
UTC = datetime.UTC
D = datetime.date(2026, 11, 23)


class FakeWhoop:
    """Stands in for the service fetchers and records every call."""

    def __init__(self, data):
        self.data = copy.deepcopy(data)
        self.calls = []

    def install(self, monkeypatch):
        monkeypatch.setattr(service, "fetch_sleeps", self.fetch_sleeps)
        monkeypatch.setattr(service, "fetch_recovery", self.fetch_recovery)
        monkeypatch.setattr(service, "fetch_cycles_ending_by", self.fetch_cycles_ending_by)
        monkeypatch.setattr(service, "fetch_workouts", self.fetch_workouts)
        return self

    def fetch_sleeps(self, account, start, end):
        self.calls.append(("sleeps", start, end))
        return self.data["sleeps"]

    def fetch_recovery(self, account, cycle_id):
        self.calls.append(("recovery", cycle_id))
        return self.data["recovery"]

    def fetch_cycles_ending_by(self, account, end, *, limit):
        self.calls.append(("cycles", end, limit))
        return self.data["cycles_before_sleep"]

    def fetch_workouts(self, account, start, end):
        self.calls.append(("workouts", start, end))
        return self.data["workouts"]


@pytest.fixture
def fake(monkeypatch):
    return FakeWhoop(SYNTHETIC).install(monkeypatch)


def _utc(text):
    return datetime.datetime.fromisoformat(text).astimezone(UTC)


class TestSleepWindow:
    def test_queries_noon_to_noon_in_the_users_zone(self, fake):
        whoop_day.load_day(object(), D, ALMATY)
        kind, start, end = fake.calls[0]
        assert kind == "sleeps"
        assert start == datetime.datetime(2026, 11, 22, 12, 0, tzinfo=ALMATY)
        assert end == datetime.datetime(2026, 11, 23, 12, 0, tzinfo=ALMATY)

    def test_takes_the_longest_non_nap_sleep(self, fake):
        result = whoop_day.load_day(object(), D, ALMATY)
        assert result.sleep["id"] == "sleep-main"

    def test_only_naps_means_no_sleep_and_no_further_calls(self, fake):
        fake.data["sleeps"] = [s for s in fake.data["sleeps"] if s["nap"]]
        result = whoop_day.load_day(object(), D, ALMATY)
        assert result.sleep is None
        assert result.recovery is None
        assert result.previous_cycle is None
        assert result.workouts == []
        assert [c[0] for c in fake.calls] == ["sleeps"]


class TestRecoveryAndPreviousDay:
    def test_recovery_comes_from_the_sleeps_cycle(self, fake):
        result = whoop_day.load_day(object(), D, ALMATY)
        assert ("recovery", 1002) in fake.calls
        assert result.recovery["score"]["recovery_score"] == 73

    def test_previous_cycle_is_the_one_ending_at_sleep_start(self, fake):
        result = whoop_day.load_day(object(), D, ALMATY)
        assert ("cycles", _utc("2026-11-22T16:49:00Z"), 2) in fake.calls
        assert result.previous_cycle["id"] == 1001

    def test_workouts_are_the_previous_cycles_sorted_oldest_first(self, fake):
        result = whoop_day.load_day(object(), D, ALMATY)
        window = (_utc("2026-11-21T17:30:00Z"), _utc("2026-11-22T16:49:00Z"))
        assert ("workouts", *window) in fake.calls
        assert [w["id"] for w in result.workouts] == ["w-hiit", "w-walk"]

    def test_no_previous_cycle_means_no_strain_and_no_workouts(self, fake):
        fake.data["cycles_before_sleep"] = [fake.data["cycles_before_sleep"][0]]
        result = whoop_day.load_day(object(), D, ALMATY)
        assert result.previous_cycle is None
        assert result.workouts == []
        assert not [c for c in fake.calls if c[0] == "workouts"]

    def test_missing_recovery_is_none(self, fake):
        fake.data["recovery"] = None
        assert whoop_day.load_day(object(), D, ALMATY).recovery is None


class TestMalformedRecords:
    @pytest.mark.parametrize("field,value", [
        ("start", "yesterday"), ("end", None), ("cycle_id", "abc"), ("nap", "no"),
    ])
    def test_bad_sleep_fields_are_provider_errors(self, fake, field, value):
        for sleep in fake.data["sleeps"]:
            sleep[field] = value
        with pytest.raises(service.WhoopProviderError):
            whoop_day.load_day(object(), D, ALMATY)

    def test_bad_cycle_timestamp_is_a_provider_error(self, fake):
        fake.data["cycles_before_sleep"][1]["start"] = 5
        with pytest.raises(service.WhoopProviderError):
            whoop_day.load_day(object(), D, ALMATY)


def _sleep(start, end, cycle_id, *, nap=False):
    return {"id": start, "cycle_id": cycle_id, "nap": nap, "start": start, "end": end}


class FakeSteps:
    """WHOOP as the step path sees it: like the real API, the sleep collection
    returns every sleep that overlaps the requested window."""

    def __init__(self, monkeypatch, *, sleeps=(), latest=None, cycles=()):
        self.sleeps = list(sleeps)
        self.latest = latest
        self.cycles = {cycle["id"]: cycle for cycle in cycles}
        self.calls = []
        monkeypatch.setattr(service, "fetch_sleeps", self.fetch_sleeps)
        monkeypatch.setattr(service, "fetch_latest_cycle", self.fetch_latest_cycle)
        monkeypatch.setattr(service, "fetch_cycle", self.fetch_cycle)
        for name in ("fetch_recovery", "fetch_workouts", "fetch_cycles_ending_by"):
            monkeypatch.setattr(service, name, self._forbidden)

    def _forbidden(self, *args, **kwargs):
        raise AssertionError("the step path must not make this WHOOP call")

    def fetch_sleeps(self, account, start, end):
        self.calls.append(("sleeps", start, end))
        return [s for s in self.sleeps if _utc(s["end"]) >= start and _utc(s["start"]) < end]

    def fetch_latest_cycle(self, account):
        self.calls.append(("latest",))
        return self.latest

    def fetch_cycle(self, account, cycle_id):
        self.calls.append(("cycle", cycle_id))
        return self.cycles.get(cycle_id)


YESTERDAY = D - datetime.timedelta(days=1)
TOMORROW = D + datetime.timedelta(days=1)
NIGHT_22 = _sleep("2026-11-21T23:00:00+05:00", "2026-11-22T07:00:00+05:00", 1001)
NIGHT_23 = _sleep("2026-11-22T23:00:00+05:00", "2026-11-23T07:00:00+05:00", 1002)
OPEN_1002 = {"id": 1002, "end": None, "step_count": 3180}
END = "2026-11-23T23:00:00+05:00"


def _steps(day, today):
    return dataclasses.asdict(whoop_day.load_step_day(object(), day, ALMATY, today))


def _step_day(date, cycle_date, cycle_id, state, steps):
    return {
        "date": date, "cycle_date": cycle_date, "cycle_id": cycle_id,
        "cycle_state": state, "step_count": steps,
    }


class TestStepsToday:
    @pytest.mark.parametrize("cycle", [OPEN_1002, {"id": 1002, "step_count": 3180}],
                             ids=["null-end", "no-end"])
    def test_open_cycle_of_todays_sleep(self, monkeypatch, cycle):
        fake = FakeSteps(monkeypatch, sleeps=[NIGHT_22, NIGHT_23], latest=cycle)
        assert _steps(D, D) == _step_day(D, D, 1002, "open", 3180)
        noons = [datetime.datetime(2026, 11, d, 12, tzinfo=ALMATY) for d in (21, 22, 23)]
        assert fake.calls[0] == ("latest",)
        assert sorted(fake.calls[1:]) == [
            ("sleeps", noons[0], noons[1]), ("sleeps", noons[1], noons[2]),
        ]

    def test_after_midnight_the_open_cycle_belongs_to_yesterday(self, monkeypatch):
        FakeSteps(monkeypatch, sleeps=[NIGHT_22, NIGHT_23], latest=OPEN_1002)
        assert _steps(TOMORROW, TOMORROW) == _step_day(TOMORROW, D, 1002, "open", 3180)

    @pytest.mark.parametrize("latest", [None, {**OPEN_1002, "end": END}], ids=["none", "closed"])
    def test_no_open_cycle_is_all_null_without_sleep_calls(self, monkeypatch, latest):
        fake = FakeSteps(monkeypatch, sleeps=[NIGHT_23], latest=latest)
        assert _steps(D, D) == _step_day(D, None, None, None, None)
        assert fake.calls == [("latest",)]

    @pytest.mark.parametrize("sleeps", [[], [NIGHT_22], [{**NIGHT_23, "nap": True}]],
                             ids=["no-sleep", "other-cycle", "nap"])
    def test_unmatched_cycle_keeps_steps_without_a_date(self, monkeypatch, sleeps):
        FakeSteps(monkeypatch, sleeps=sleeps, latest=OPEN_1002)
        assert _steps(D, D) == _step_day(D, None, 1002, "open", 3180)

    def test_two_matching_days_keep_steps_without_a_date(self, monkeypatch):
        FakeSteps(monkeypatch, sleeps=[{**NIGHT_22, "cycle_id": 1002}, NIGHT_23], latest=OPEN_1002)
        assert _steps(D, D) == _step_day(D, None, 1002, "open", 3180)

    def test_sleep_past_noon_belongs_to_the_day_it_started_in(self, monkeypatch):
        late = _sleep("2026-11-23T06:00:00+05:00", "2026-11-23T13:00:00+05:00", 1002)
        FakeSteps(monkeypatch, sleeps=[late], latest=OPEN_1002)
        assert _steps(TOMORROW, TOMORROW) == _step_day(TOMORROW, D, 1002, "open", 3180)


class TestStepsEarlierDay:
    @pytest.mark.parametrize("end,state", [(None, "open"), (END, "closed")])
    def test_uses_the_cycle_of_its_own_sleep(self, monkeypatch, end, state):
        fake = FakeSteps(
            monkeypatch, sleeps=[NIGHT_22, NIGHT_23], cycles=[{**OPEN_1002, "end": end}]
        )
        assert _steps(D, TOMORROW) == _step_day(D, D, 1002, state, 3180)
        assert [call[0] for call in fake.calls] == ["sleeps", "cycle"]

    @pytest.mark.parametrize("sleeps", [[], [NIGHT_23]], ids=["no-sleep", "cycle-404"])
    def test_no_sleep_or_missing_cycle_is_all_null(self, monkeypatch, sleeps):
        FakeSteps(monkeypatch, sleeps=sleeps)
        assert _steps(D, TOMORROW) == _step_day(D, None, None, None, None)

    def test_sleep_past_noon_does_not_count_for_the_next_day(self, monkeypatch):
        late = _sleep("2026-11-22T06:00:00+05:00", "2026-11-22T13:00:00+05:00", 1001)
        short = _sleep("2026-11-23T02:00:00+05:00", "2026-11-23T07:00:00+05:00", 1002)
        cycles = [{"id": 1001, "end": END, "step_count": 9000}, OPEN_1002]
        FakeSteps(monkeypatch, sleeps=[late, short], cycles=cycles)
        assert _steps(YESTERDAY, TOMORROW) == _step_day(YESTERDAY, YESTERDAY, 1001, "closed", 9000)
        assert _steps(D, TOMORROW) == _step_day(D, D, 1002, "open", 3180)

    @pytest.mark.parametrize("start,own_day", [
        ("2026-11-22T11:30:00+05:00", YESTERDAY),
        ("2026-11-22T12:00:00+05:00", D),
    ])
    def test_noon_splits_the_days_by_sleep_start(self, monkeypatch, start, own_day):
        sleep = _sleep(start, "2026-11-22T18:00:00+05:00", 1002)
        FakeSteps(monkeypatch, sleeps=[sleep], cycles=[OPEN_1002])
        found = [day for day in (YESTERDAY, D) if _steps(day, TOMORROW)["cycle_id"]]
        assert found == [own_day]


class TestMalformedSteps:
    @pytest.mark.parametrize("bad", [
        {"step_count": -1}, {"step_count": True}, {"step_count": "3180"}, {"step_count": 1.5},
        {"id": "1002"}, {"id": None}, {"id": True}, {"end": "later"}, {"end": 5},
    ], ids=str)
    def test_bad_cycle_fields_are_provider_errors(self, monkeypatch, bad):
        cycle = {**OPEN_1002, **bad}
        FakeSteps(monkeypatch, sleeps=[NIGHT_23], latest=cycle)
        with pytest.raises(service.WhoopProviderError):
            _steps(D, D)

    def test_another_cycle_than_requested_is_a_provider_error(self, monkeypatch):
        FakeSteps(monkeypatch, sleeps=[NIGHT_23])
        other = {**OPEN_1002, "id": 7}
        monkeypatch.setattr(service, "fetch_cycle", lambda account, cycle_id: other)
        with pytest.raises(service.WhoopProviderError):
            _steps(D, TOMORROW)

    def test_records_outside_the_window_are_still_checked(self, monkeypatch):
        late = _sleep("2026-11-22T06:00:00+05:00", "2026-11-22T13:00:00+05:00", "bad")
        FakeSteps(monkeypatch, sleeps=[late, NIGHT_23], cycles=[OPEN_1002])
        with pytest.raises(service.WhoopProviderError):
            _steps(D, TOMORROW)


REAL_FIXTURES = sorted(FIXTURES.glob("real_*.json"))


@pytest.mark.skipif(not REAL_FIXTURES, reason="no local real-day WHOOP fixture (gitignored)")
@pytest.mark.parametrize("path", REAL_FIXTURES, ids=[p.name for p in REAL_FIXTURES])
def test_real_day_fixture_maps(monkeypatch, path):
    data = json.loads(path.read_text())
    FakeWhoop(data).install(monkeypatch)
    result = whoop_day.load_day(object(), datetime.date.fromisoformat(data["date"]), ALMATY)
    assert result.sleep is not None
    expected = data.get("expected_markdown")
    if expected:
        from whoop_sync.formatting import format_whoop_day

        assert format_whoop_day(result) == expected
