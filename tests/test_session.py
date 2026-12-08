"""Boundary tests for scripts/session.py (run: uv run --with pytest pytest tests -q)."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT_DIR / "scripts"
SS = SCRIPTS / "session.py"
WS = SCRIPTS / "workspace.py"

sys.path.insert(0, str(SCRIPTS))
import session  # noqa: E402

TERM = "2026-Fall"
NOW = "2026-10-17T09:00:00+03:00"
MASTERY_HEAD = ("# Mastery\n\n| topic | status | evidence | evidence_date | last_check | assisted | "
                "unassisted | frustration_override |\n|---|---|---|---|---|---|---|---|\n")


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Windows ignores HOME
    return home


@pytest.fixture
def root(home):
    _ok(WS, home, "init", {})
    return home / "learning"


def _run(script: Path, home: Path, cmd: str, payload) -> subprocess.CompletedProcess:
    stdin = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return subprocess.run([sys.executable, str(script), cmd], input=stdin, capture_output=True,
                          env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)})


def _ok(script: Path, home: Path, cmd: str, payload) -> dict:
    proc = _run(script, home, cmd, payload)
    assert proc.returncode == 0, proc.stderr.decode()
    assert proc.stderr == b"" and proc.stdout.count(b"\n") == 1
    return json.loads(proc.stdout)


def ok(home: Path, cmd: str, payload) -> dict:
    out = _ok(SS, home, cmd, payload)
    assert isinstance(out["line"], str) and out["line"]
    return out


def fails(home: Path, cmd: str, payload, needle: str = "") -> str:
    proc = _run(SS, home, cmd, payload)
    assert proc.returncode == 2, proc.stderr.decode()
    assert proc.stdout == b""
    err = proc.stderr.decode()
    assert err.startswith("session.py: ") and err.count("\n") == 1, err
    assert "Traceback" not in err
    assert needle in err, err
    return err


def course(home: Path, name: str = "CS201 Theory", term: str = TERM, *, mastery=(), save=None) -> Path:
    out = _ok(WS, home, "course", {"term": term, "course": name})
    cdir = Path(out["course_dir"])
    rows = "".join(f"| {t} | {s} | ev | {d} | {d} | {a} | {u} | |\n" for t, s, d, a, u in mastery)
    (cdir / ".state" / "mastery.md").write_text(MASTERY_HEAD + rows, encoding="utf-8")
    if save is not None:
        (cdir / ".state" / "save.md").write_text(
            "# Save\n\n" + "".join(f"{k}: {v}\n" for k, v in save.items()), encoding="utf-8")
    return cdir


def profile(root: Path, exams=(), active=()) -> None:
    text = "# Profile\n\nlevel:\n\n## Exam dates\n| course | exam | date |\n|---|---|---|\n"
    text += "".join(f"| {c} | {e} | {d} |\n" for c, e, d in exams)
    text += "\n## Active courses\n| course | path |\n|---|---|\n"
    text += "".join(f"| {c} | {p} |\n" for c, p in active)
    (root / ".state" / "profile.md").write_text(text, encoding="utf-8")


TWO_LEFT = [("Heaps", "mastered", "2026-10-10", 0, 1), ("Graphs", "gap", "2026-10-10", 1, 0),
            ("Sorting", "unseen", "", 0, 0)]


def snapshot(path: Path) -> dict:
    return {str(p): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in sorted(path.rglob("*"))}


# --- start: I/O matrix -------------------------------------------------------------

def test_calm(home, root):
    course(home, mastery=TWO_LEFT, save={"next_topic": "Sorting"})
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    out = ok(home, "start", {"now": NOW})
    assert out["class"]["class"] == "Standard" and out["class"]["reason"] == "calm"
    assert out["class"]["days_to_exam"] == 19
    assert out["line"] == out["class"]["line"] == "Standard delivery: exam in 19 days"
    assert out["topic"] == {"name": "Sorting", "status": "unseen", "evidence_date": None, "stale": False,
                            "attempt_first": False}
    assert out["remaining"] == [{"name": "Graphs", "status": "gap", "scope": None},
                                {"name": "Sorting", "status": "unseen", "scope": None}]
    assert set(out["class"]) == {"class", "reason", "hours_to_exam", "days_to_exam", "line", "decided_by"}
    assert (out["exam"], out["exam_name"], out["q0"], out["code"]) == ("2026-11-05", "final", False, "CS201")
    assert out["inferred"] is True and out["first_contact"] is None
    assert (out["exam_problems"], out["ask_exam_time"], out["ask_exam_ahead"]) == ([], False, False)
    assert out["exam_date"] == "2026-11-05"
    assert set(out) == {"root", "courses", "term", "course", "course_dir", "code", "inferred", "exam",
                        "exam_date", "exam_name", "q0", "exam_problems", "ask_exam_time", "ask_exam_ahead",
                        "ask_exam_scope", "scope_words", "remaining", "remaining_line",
                        "class", "topic", "route_line", "first_contact", "scope", "gauge", "debrief",
                        "preference_session", "line"}
    assert out["scope"] is None and out["ask_exam_scope"] is False


def test_near_exam_is_urgent_floor(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-10-19T00:00:00+03:00")])
    out = ok(home, "start", {"now": "2026-10-17T18:00:00+03:00"})
    assert out["class"]["class"] == "Urgent" and out["class"]["reason"] == "floor"
    assert out["class"]["hours_to_exam"] == 30


def test_date_only_exam_two_days_ahead_is_standard(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-10-19")])
    out = ok(home, "start", {"now": "2026-10-17T18:00:00+03:00"})
    assert (out["class"]["class"], out["class"]["hours_to_exam"]) == ("Standard", None)


def test_no_date_row_asks_q0(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("MATH101", "final", "2026-11-05")])
    out = ok(home, "start", {"now": NOW})
    assert out["q0"] is True and out["exam"] is None
    assert out["class"]["reason"] == "unknown"


def test_unknown_row_is_standard_without_q0(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "unknown")])
    out = ok(home, "start", {"now": NOW})
    assert out["q0"] is False and out["exam"] is None
    assert out["class"]["class"] == "Standard" and out["class"]["reason"] == "unknown"


def test_past_exam_only_asks_q0(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "midterm", "2026-10-16")])
    out = ok(home, "start", {"now": NOW})
    assert out["q0"] is True and out["exam"] is None


def test_earliest_future_row_wins_over_unknown(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-12-20"), ("cs201", "midterm", "2026-11-01"),
                         ("CS201", "quiz", "unknown"), ("CS201", "old", "2026-10-01"),
                         ("CS201", "bad", "2026-13-45")])
    out = ok(home, "start", {"now": NOW})
    assert (out["exam"], out["exam_name"], out["q0"]) == ("2026-11-01", "midterm", False)


def test_exam_today_is_urgent(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-10-17")])
    out = ok(home, "start", {"now": NOW})
    assert out["class"]["reason"] == "today" and out["class"]["hours_to_exam"] is None
    assert out["line"] == "Urgent delivery: exam today, time unknown"


# --- start: exam date and time -----------------------------------------------------

EVE = "2026-11-02T21:14:46+02:00"


def test_issue_29_exam_time_is_used_not_skipped(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "midterm", "2026-11-03T12:30:00+02:00"), ("CS201", "final", "2027-01-04")])
    out = ok(home, "start", {"now": EVE})
    assert (out["exam"], out["exam_name"], out["q0"]) == ("2026-11-03T12:30:00+02:00", "midterm", False)
    assert out["exam_date"] == "2026-11-03"  # the calendar day, for forecast blocks and pending_debrief
    assert (out["class"]["class"], out["class"]["reason"]) == ("Urgent", "floor")
    assert out["class"]["hours_to_exam"] == 15.25
    assert out["line"] == "Urgent delivery: exam in 15 hours"


@pytest.mark.parametrize("cell,klass,reason,hours,line", [
    ("2026-11-03T13:00:00+02:00", "Urgent", "floor", 16, "Urgent delivery: exam in 16 hours"),
    ("2026-11-03 13:00", "Urgent", "floor", 16, "Urgent delivery: exam in 16 hours"),  # now's offset
    ("2026-11-03T11:00:00Z", "Urgent", "floor", 16, "Urgent delivery: exam in 16 hours"),  # 13:00 at +02:00
    ("2026-11-03", "Urgent", "tomorrow", None, "Urgent delivery: exam tomorrow, time unknown"),
    ("2026-11-05", "Standard", "calm", None, "Standard delivery: exam in 3 days"),
    ("2026-11-04T21:00:00+02:00", "Urgent", "floor", 48, "Urgent delivery: exam in 48 hours"),
    ("2026-11-04T21:01:00+02:00", "Standard", "calm", 48.02, "Standard delivery: exam in 2 days"),
])
def test_exam_cell_with_time_date_only_and_48_hour_boundary(home, root, cell, klass, reason, hours, line):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "midterm", cell)])
    out = ok(home, "start", {"now": "2026-11-02T21:00:00+02:00"})
    assert out["exam_name"] == "midterm"
    assert (out["class"]["class"], out["class"]["reason"], out["class"]["hours_to_exam"]) == (klass, reason, hours)
    assert out["line"] == line


def test_exam_earlier_today_has_passed(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "quiz", "2026-11-02T09:00:00+02:00"), ("CS201", "final", "2027-01-04")])
    out = ok(home, "start", {"now": EVE})
    assert (out["exam"], out["exam_name"]) == ("2027-01-04", "final")


def test_date_only_exam_orders_before_a_timed_exam_that_day(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "lab", "2026-11-03T09:00:00+02:00"), ("CS201", "quiz", "2026-11-03")])
    out = ok(home, "start", {"now": EVE})
    assert out["exam_name"] == "quiz" and out["class"]["reason"] == "tomorrow"


def test_unreadable_exam_cell_is_reported_not_ignored(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "midterm", "Nov 3 12:30"), ("CS201", "quiz", "2026-11-03T25:00"),
                         ("MATH1", "final", "soon"), ("CS201", "final", "2027-01-04")])
    out = ok(home, "start", {"now": EVE})
    assert out["exam_problems"] == [{"exam": "midterm", "date": "Nov 3 12:30"},
                                    {"exam": "quiz", "date": "2026-11-03T25:00"}]
    assert out["exam_name"] == "final"
    profile(root, exams=[("CS201", "final", "2027-01-04")])
    assert ok(home, "start", {"now": EVE})["exam_problems"] == []


@pytest.mark.parametrize("cell,ask_time,ask_ahead", [
    ("2026-11-02", True, True),               # date only, today: time and "still ahead?"
    ("2026-11-03", True, False),              # tomorrow
    ("2026-11-04", True, False),              # within two days
    ("2026-11-05", False, False),             # three days ahead: not yet
    ("2026-11-03 time unknown", False, False),  # asked once already: never again
    ("2026-11-02 Time  Unknown", False, True),  # still asked whether it is ahead
    ("2026-11-03T12:30:00+02:00", False, False),
])
def test_two_day_time_ask_and_exam_day_ahead_ask(home, root, cell, ask_time, ask_ahead):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "midterm", cell)])
    out = ok(home, "start", {"now": EVE})
    assert (out["ask_exam_time"], out["ask_exam_ahead"]) == (ask_time, ask_ahead)
    assert out["exam_problems"] == [] and out["exam_name"] == "midterm"
    if "time unknown" in cell.casefold():
        assert out["exam"] == cell.split()[0]
        assert out["class"]["hours_to_exam"] is None


def test_no_exam_asks_nothing_about_its_time(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "unknown")])
    out = ok(home, "start", {"now": EVE})
    assert (out["ask_exam_time"], out["ask_exam_ahead"]) == (False, False)
    assert out["exam_date"] is None


def test_course_pick_latest_last_session(home, root):
    course(home, "CS201 Theory", save={"last_session": "2026-10-10 18:00"})
    course(home, "MATH101 Calculus", save={"last_session": "2026-10-12 09:30"})
    profile(root, active=[("CS201", f"{TERM}/CS201 Theory")])
    out = ok(home, "start", {"now": NOW})
    assert out["course"] == "MATH101 Calculus" and out["inferred"] is True and out["code"] == "MATH101"


def test_course_pick_tie_first_by_name(home, root):
    course(home, "MATH101 Calculus", save={"last_session": "2026-10-12 09:30"})
    course(home, "CS201 Theory", save={"last_session": "2026-10-12 09:30"})
    assert ok(home, "start", {"now": NOW})["course"] == "CS201 Theory"


def test_course_pick_invalid_last_session_ignored(home, root):
    course(home, "CS201 Theory", save={"last_session": "2026-10-12 25:99"})
    course(home, "MATH101 Calculus", save={"last_session": "2026-10-01"})
    assert ok(home, "start", {"now": NOW})["course"] == "MATH101 Calculus"


def test_course_pick_active_courses(home, root):
    course(home, "CS201 Theory")
    course(home, "MATH101 Calculus")
    profile(root, active=[("PHY1", f"{TERM}/PHY1 Gone"), ("CS201", f"{TERM}/CS201 Theory")])
    assert ok(home, "start", {"now": NOW})["course"] == "CS201 Theory"


def test_course_pick_last_in_term_order(home, root):
    course(home, "ZZ9 Late", term="2026-Spring")
    course(home, "AA1 First", term="2026-Fall")
    course(home, "BB2 Other", term="2025-Q2")
    out = ok(home, "start", {"now": NOW})
    assert (out["term"], out["course"]) == ("2026-Fall", "AA1 First")


def test_course_given_is_not_inferred(home, root):
    course(home, "CS201 Theory", save={"last_session": "2026-10-12 09:30"})
    course(home, "MATH101 Calculus")
    out = ok(home, "start", {"now": NOW, "course": "MATH101 Calculus", "term": TERM})
    assert out["course"] == "MATH101 Calculus" and out["inferred"] is False


def test_course_in_two_terms_needs_term(home, root):
    course(home, "CS201 Theory", term="2026-Fall")
    course(home, "CS201 Theory", term="2027-Spring")
    fails(home, "start", {"now": NOW, "course": "CS201 Theory"}, "term")
    out = ok(home, "start", {"now": NOW, "course": "CS201 Theory", "term": "2027-Spring"})
    assert out["term"] == "2027-Spring"


def test_term_alone_limits_pick(home, root):
    course(home, "CS201 Theory", term="2026-Fall")
    course(home, "OLD1 Thing", term="2027-Spring")
    assert ok(home, "start", {"now": NOW, "term": "2026-Fall"})["course"] == "CS201 Theory"
    fails(home, "start", {"now": NOW, "term": "2025-Fall"}, "term")


def test_topic_falls_back_to_first_remaining(home, root):
    course(home, mastery=TWO_LEFT, save={"next_topic": "Heaps"})  # mastered, not remaining
    assert ok(home, "start", {"now": NOW})["topic"]["name"] == "Graphs"


def test_topic_null_when_route_done(home, root):
    course(home, mastery=[("Heaps", "mastered", "2026-10-10", 0, 1)], save={"next_topic": "Heaps"})
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    out = ok(home, "start", {"now": NOW})
    assert out["topic"] is None and out["remaining"] == []
    assert out["route_line"] == ROUTE_DONE


def test_topic_stale_flag(home, root):
    course(home, mastery=[("Graphs", "gap", "2026-10-02", 1, 0)])
    assert ok(home, "start", {"now": NOW})["topic"]["stale"] is True


def test_start_topic_attempt_first(home, root):
    course(home, mastery=[("Graphs", "shaky", "2026-10-10", 3, 0)])
    assert ok(home, "start", {"now": NOW})["topic"]["attempt_first"] is True


# --- start: the route (D1) ----------------------------------------------------------

NO_ROUTE = ("No topics on the route yet: drop the outline, slides or past papers into `_inbox/` "
            "and run mimir-ingest.")
ROUTE_DONE = ("Your route is complete: every topic is mastered in mastery.md. "
              "Want a `mimir-quiz` to keep it fresh?")


def index(cdir: Path, registry=(), topics=()) -> None:
    """Write the course INDEX.md: registry (path, role) rows and (topic, target) rows."""
    text = ("# INDEX\n\n## Registry\n| path | term | role | pages | fidelity |\n|---|---|---|---|---|\n"
            + "".join(f"| {p} | {TERM} | {r} | 3 | text |\n" for p, r in registry)
            + "\n## Topics\n| topic | file#anchor |\n|---|---|\n"
            + "".join(f"| {t} | {f} |\n" for t, f in topics))
    (cdir / "INDEX.md").write_text(text, encoding="utf-8")


SLIDES = [("slides/w1.pdf", "slides"), ("slides/w2.pdf", "slides")]
SLIDE_TOPICS = [("Heaps", "slides/w1.pdf#page=1"), ("Graphs", "slides/w1.pdf#page=2"),
                ("heaps", "slides/w2.pdf#page=1"), ("Sorting  \\| merge", "slides/w2.pdf#page=3")]


def test_route_empty_is_no_route_yet(home, root):
    cdir = course(home)
    out = ok(home, "start", {"now": NOW})
    assert out["topic"] is None and out["remaining"] == []
    assert out["route_line"] == NO_ROUTE
    index(cdir, SLIDES)  # files indexed, no topics
    assert ok(home, "start", {"now": NOW})["route_line"] == NO_ROUTE


def test_route_from_index_without_outline(home, root):
    cdir = course(home)
    index(cdir, SLIDES, SLIDE_TOPICS)
    out = ok(home, "start", {"now": NOW})
    # ingestion order, no duplicate
    assert out["remaining"] == [{"name": "Heaps", "status": "unseen", "scope": None},
                                {"name": "Graphs", "status": "unseen", "scope": None},
                                {"name": "Sorting | merge", "status": "unseen", "scope": None}]
    assert out["topic"]["name"] == "Heaps" and out["route_line"] is None
    assert ok(home, "start", {"now": NOW})["remaining"] == out["remaining"]  # repeat start: same route


def test_route_from_past_papers_keeps_studied_rows(home, root):
    cdir = course(home, mastery=[("Graphs", "mastered", "2026-10-16", 0, 1)])
    index(cdir, [("past-papers/2024.pdf", "past-papers")],
          [("Heaps", "past-papers/2024.pdf#page=1"), ("graphs", "past-papers/2024.pdf#page=2")])
    out = ok(home, "start", {"now": NOW})
    assert out["remaining"] == [{"name": "Heaps", "status": "unseen", "scope": None}]  # Graphs mastered, not duplicated
    assert out["topic"]["name"] == "Heaps"
    progress = ok(home, "progress", {"now": NOW})
    assert [t["name"] for t in progress["topics"]] == ["Graphs", "Heaps"]


def test_route_outline_is_kept(home, root):
    cdir = course(home, mastery=[("Graphs", "unseen", "", 0, 0)])
    index(cdir, [("outline/syllabus.pdf", "outline")] + SLIDES, SLIDE_TOPICS)
    out = ok(home, "start", {"now": NOW})
    assert out["remaining"] == [{"name": "Graphs", "status": "unseen", "scope": None}]


def test_route_all_mastered_fresh_is_complete(home, root):
    cdir = course(home, mastery=[("Heaps", "mastered", "2026-10-16", 0, 1),
                                 ("Graphs", "mastered", "2026-10-10", 0, 1)])
    index(cdir, SLIDES, SLIDE_TOPICS[:2])
    out = ok(home, "start", {"now": NOW})
    assert out["topic"] is None and out["route_line"] == ROUTE_DONE


def test_route_all_mastered_stale_rechecks_one(home, root):
    course(home, mastery=[("Heaps", "mastered", "2026-10-16", 0, 1),
                          ("Graphs", "mastered", "2026-09-01", 0, 1),
                          ("Sorting", "mastered", "2026-09-02", 0, 1)])
    out = ok(home, "start", {"now": NOW})
    assert out["remaining"] == [] and out["route_line"] is None
    assert out["topic"] == {"name": "Graphs", "status": "mastered", "evidence_date": "2026-09-01",
                            "stale": True, "attempt_first": False}


def test_first_contact_from_logs(home, root):
    cdir = course(home)
    logs = cdir / ".state" / "logs"
    (logs / "2026-10-01-0900.md").write_text("## Quiz\nstarted: 2026-10-01T09:00:00+03:00\n", encoding="utf-8")
    (logs / "2026-10-02-0900.md").write_text(
        "started: 2026-10-02T10:00:00+03:00\nfirst_contact:\nfirst_contact: 2026-10-02T09:00:00+03:00\n",
        encoding="utf-8")
    (logs / "2026-10-03-0900.md").write_text("first_contact: later\n", encoding="utf-8")
    assert ok(home, "start", {"now": NOW})["first_contact"] == "2026-10-02T09:00:00+03:00"


def test_first_contact_falls_back_to_started_for_cram_bill(home, root):
    cdir = due_course(home, root)
    log(cdir, "2026-11-04-1751", session_log("2026-11-04T17:51:03+02:00", "2026-11-04T18:21:03+02:00"))
    before = snapshot(root)
    assert ok(home, "start", {"now": DUE_NOW})["first_contact"] == "2026-11-04T17:51:03+02:00"
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["cram"]["session_count"] == 1 and out["cram"]["actual_minutes"] == 30
    assert out["line"] == "Cram bill: 30 min studied in 1 session. First contact: 1 day before the exam."
    assert snapshot(root) == before


def test_first_contact_fallback_skips_invalid_moments_in_log_name_order(home, root):
    cdir = course(home)
    log(cdir, "2026-10-03-0900", "started: 2026-10-03T09:00:00+03:00\n")
    log(cdir, "2026-10-02-0900", "first_contact: soon\nstarted:\nstarted: 2026-13-01\n"
        "started: 2026-10-02T09:00:00+03:00\nstarted: 2026-10-02T10:00:00+03:00\n")
    log(cdir, "2026-10-01-0900", "first_contact:\nstarted: yesterday\n")
    (cdir / ".state" / "logs" / "2026-09-30-0900.md").write_bytes(b"started: \xff\n")
    assert ok(home, "start", {"now": NOW})["first_contact"] == "2026-10-02T09:00:00+03:00"


def test_no_course_yet(home, root):
    out = ok(home, "start", {"now": NOW})
    assert out["course"] is None and out["courses"] == [] and "mimir-ingest" in out["line"]


def test_course_without_index_is_not_a_course(home, root):
    cdir = course(home)
    (cdir / "INDEX.md").unlink()
    assert ok(home, "start", {"now": NOW})["course"] is None


def test_no_workspace(home):
    fails(home, "start", {"now": NOW}, "no workspace")


# --- check -------------------------------------------------------------------------

def test_check_attempt_first(home, root):
    course(home, mastery=[("On", "shaky", "2026-10-10", 3, 0), ("Below", "shaky", "2026-10-10", 2, 0),
                          ("Solved", "shaky", "2026-10-10", 5, 1)])
    out = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory",
                             "topics": ["On", "Below", "Solved", "Absent"]})
    by = {t["name"]: t for t in out["topics"]}
    assert by["On"]["attempt_first"] is True
    assert by["Below"]["attempt_first"] is False
    assert by["Solved"]["attempt_first"] is False
    assert by["Absent"]["attempt_first"] is False and by["Absent"]["status"] == "unseen"


def test_check_attempt_first_needs_known_status(home, root):
    course(home, mastery=[("Weird", "bogus", "2026-10-10", 3, 0), ("Four", "gap", "2026-10-10", 4, 0)])
    out = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory",
                             "topics": ["Weird", "Four"]})
    by = {t["name"]: t for t in out["topics"]}
    assert by["Weird"]["status"] == "unseen" and by["Weird"]["attempt_first"] is False
    assert by["Four"]["attempt_first"] is True


def test_check_stale_boundary(home, root):
    course(home, mastery=[("Old", "shaky", "2026-10-02", 2, 1), ("Edge", "mastered", "2026-10-03", 0, 3),
                          ("Nodate", "gap", "", 0, 0), ("Baddate", "gap", "soon", 0, 0),
                          ("Fresh", "unseen", "", 0, 0), ("Odd", "weird", "2026-01-01", "x", 1)])
    out = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory",
                             "topics": ["old", "Edge", "Nodate", "Baddate", "Fresh", "Missing", "Odd"]})
    by = {t["name"]: t for t in out["topics"]}
    assert by["Old"] == {"name": "Old", "status": "shaky", "evidence_date": "2026-10-02",
                         "assisted": 2, "unassisted": 1, "stale": True,
                         "attempt_first": False}  # 15 days
    assert by["Edge"]["stale"] is False  # exactly 14 days
    assert by["Nodate"]["stale"] is True and by["Baddate"]["stale"] is True
    assert by["Baddate"]["evidence_date"] is None
    assert by["Fresh"]["stale"] is False
    assert by["Missing"] == {"name": "Missing", "status": "unseen", "evidence_date": None,
                             "assisted": 0, "unassisted": 0, "stale": False,
                             "attempt_first": False}
    assert by["Odd"]["status"] == "unseen" and by["Odd"]["assisted"] == 0
    assert out["line"] == "7 topics checked, 3 stale: Old, Nodate, Baddate."


def test_check_unknown_course(home, root):
    course(home)
    fails(home, "check", {"now": NOW, "term": TERM, "course": "NOPE1 X", "topics": ["a"]}, "course")


def test_check_bad_topics(home, root):
    course(home)
    base = {"now": NOW, "term": TERM, "course": "CS201 Theory"}
    fails(home, "check", {**base, "topics": []}, "topics")
    fails(home, "check", {**base, "topics": ["ok", 3]}, "topics[2]")
    fails(home, "check", {**base, "topics": ["a\nb"]}, "topics[1]")


def test_check_refuses_symlinked_course(home, root, tmp_path):
    real = course(home)
    link = root / TERM / "LINK1 Alias"
    link.symlink_to(real)
    fails(home, "check", {"now": NOW, "term": TERM, "course": "LINK1 Alias", "topics": ["a"]}, "symlink")


# --- no episode clock ------------------------------------------------------------

def test_no_clock_subcommand(home):
    """Sessions run until the student ends them: there is no episode timer."""
    proc = _run(SS, home, "clock", {"start": NOW, "now": NOW})
    assert proc.returncode == 2 and proc.stdout == b""
    assert not hasattr(session, "EPISODE_MIN_MINUTES") and not hasattr(session, "EPISODE_MAX_MINUTES")


# --- close: the end stamp, once ----------------------------------------------------

def close_args(cdir: Path, now: str, started: str = NOW, log_name: str = "2026-10-17-0900") -> dict:
    return {"now": now, "term": TERM, "course": cdir.name, "log": log_name, "started": started}


def test_close_stamps_the_end_once(home, root):
    cdir = course(home)
    log(cdir, "2026-10-17-0900", session_log(NOW))
    path = cdir / ".state/logs/2026-10-17-0900.md"
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:47:30+03:00"))
    assert out["ended"] == "2026-10-17T10:47:30+03:00" and out["already_closed"] is False
    assert (out["minutes"], out["last_session"]) == (107, "2026-10-17 10:47")
    assert out["line"] == "Session closed after 107 min."
    assert path.read_text(encoding="utf-8") == session_log(NOW, "2026-10-17T10:47:30+03:00")
    before = snapshot(home)
    again = ok(home, "close", close_args(cdir, "2026-10-17T11:30:00+03:00"))  # a second close
    assert snapshot(home) == before  # writes nothing: one ended stamp per session
    assert again["ended"] == out["ended"] and again["already_closed"] is True
    assert (again["minutes"], again["last_session"]) == (107, "2026-10-17 10:47")
    assert again["line"] == "Session already closed after 107 min."


def test_close_refusals_write_nothing(home, root):
    cdir = course(home)
    log(cdir, "2026-10-17-0900", session_log(NOW))
    later = "2026-10-17T09:30:00+03:00"
    before = snapshot(home)
    fails(home, "close", close_args(cdir, "2026-10-17T08:59:00+03:00"), "now is before started")
    fails(home, "close", close_args(cdir, "2026-10-17T09:30:00"), "offset")
    fails(home, "close", close_args(cdir, later, started="2026-10-17T09:01:00+03:00"), "no started")
    fails(home, "close", close_args(cdir, later, log_name="2026-10-17-0901"), "not found")
    fails(home, "close", close_args(cdir, later, log_name="../../profile"), "log must be")
    fails(home, "close", {**close_args(cdir, later), "course": "NOPE1 X"}, "course")
    fails(home, "close", {**close_args(cdir, later), "x": 1}, "unknown field 'x'")
    fails(home, "close", {k: v for k, v in close_args(cdir, later).items() if k != "started"}, "started is required")
    assert snapshot(home) == before


def test_close_never_stamps_over_a_later_session(home, root):
    cdir = course(home)
    second = "2026-10-17T09:00:40+03:00"
    log(cdir, "2026-10-17-0900", session_log(NOW) + session_log(second))
    before = snapshot(home)
    fails(home, "close", close_args(cdir, "2026-10-17T10:00:00+03:00"), "later session")
    assert snapshot(home) == before
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:00:00+03:00", started=second))
    assert out["minutes"] == 59 and out["already_closed"] is False


RESULTS_EVERY_KIND = (
    "## Results\n"
    "- q1 [from the past paper] (Recursion): unassisted solve\n"
    "- q2 (Recursion): assisted solve\n"
    "- q3 (Graphs): partial\n"
    "- q4 (Graphs): wrong\n"
    "- q5 (Graphs): wrong\n"
    "- Graphs frustration override: answer given\n"
    "- q6 (Graphs): after frustration override, not counted\n"
    "- item 7 [practice] (Trees): not reached\n"
    "- Proof past question [2023 final]: not reached\n"
    "\n## Verifier disagreements\n"
    "- 2026-10-17 item q4 (Graphs): fixed, checker said: wrong\n"
)


def test_close_counts_every_results_line_kind(home, root):
    """The counts come from the log's results lines, not from what the tutor remembers."""
    cdir = course(home)
    log(cdir, "2026-10-17-0900", session_log(NOW, extra=RESULTS_EVERY_KIND))
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:47:30+03:00"))
    assert out["results"] == {"unassisted": 1, "assisted": 1, "partial": 1, "wrong": 2, "not reached": 2}


def test_close_with_no_results_counts_zeros(home, root):
    """A session ended after zero items reports zero for every outcome, never a missing count."""
    cdir = course(home)
    log(cdir, "2026-10-17-0900", session_log(NOW))
    out = ok(home, "close", close_args(cdir, "2026-10-17T09:05:00+03:00"))
    assert out["results"] == {"unassisted": 0, "assisted": 0, "partial": 0, "wrong": 0, "not reached": 0}


def test_repeated_close_returns_the_same_counts(home, root):
    cdir = course(home)
    log(cdir, "2026-10-17-0900", session_log(NOW, extra=RESULTS_EVERY_KIND))
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:47:30+03:00"))
    again = ok(home, "close", close_args(cdir, "2026-10-17T11:30:00+03:00"))
    assert again["already_closed"] is True
    assert again["results"] == out["results"] == {"unassisted": 1, "assisted": 1, "partial": 1, "wrong": 2,
                                                  "not reached": 2}


def test_close_counts_only_this_sessions_block(home, root):
    """An earlier session in the same log keeps its own counts; neither block leaks into the other."""
    cdir = course(home)
    first, second = "2026-10-17T08:00:00+03:00", NOW
    earlier = session_log(first, "2026-10-17T08:30:00+03:00",
                          extra="## Results\n- q1 (Graphs): wrong\n- q2 (Graphs): unassisted solve\n")
    this = session_log(second, extra="## Results\n- q3 (Trees): partial\n- q4 (Trees): not reached\n")
    log(cdir, "2026-10-17-0900", earlier + this)
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:00:00+03:00", started=second))
    assert out["results"] == {"unassisted": 0, "assisted": 0, "partial": 1, "wrong": 0, "not reached": 1}
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:00:00+03:00", started=first))
    assert out["already_closed"] is True
    assert out["results"] == {"unassisted": 1, "assisted": 0, "partial": 0, "wrong": 1, "not reached": 0}


def test_closed_session_counts_in_the_cram_bill(home, root):
    cdir = due_course(home, root)
    started = "2026-11-01T20:00:00+02:00"
    log(cdir, "2026-11-01-2000", session_log(started, extra=f"first_contact: {started}\n"))
    for _ in range(2):
        ok(home, "close", close_args(cdir, "2026-11-01T21:30:00+02:00", started, "2026-11-01-2000"))
    assert ok(home, "debrief", {"now": DUE_NOW})["cram"]["actual_minutes"] == 90


# --- error contract ------------------------------------------------------------------

def test_bad_inputs(home, root):
    course(home)
    fails(home, "start", {"now": "yesterday"}, "now")
    fails(home, "start", {"now": "2026-10-17"}, "now must include a time")
    fails(home, "start", {}, "now is required")
    fails(home, "start", {"now": NOW, "extra": 1}, "unknown field 'extra'")
    fails(home, "start", {"now": NOW, "course": "NOPE1 X"}, "course 'NOPE1 X'")
    fails(home, "start", {"now": NOW, "course": "../x"}, "course")
    fails(home, "start", {"now": NOW, "term": "Fall"}, "term")
    fails(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory", "topics": ["a"], "x": 1},
          "unknown field 'x'")
    fails(home, "start", b"not json", "not valid JSON")


def test_exam_beyond_horizon_is_ignored(home, root):
    course(home)
    profile(root, exams=[("CS201", "final", "2028-01-01")])
    out = ok(home, "start", {"now": NOW})
    assert out["exam"] is None and out["q0"] is True
    profile(root, exams=[("CS201", "final", "2028-01-01"), ("CS201", "midterm", "2027-10-18")])
    out = ok(home, "start", {"now": NOW})  # exactly 366 days ahead is still in range
    assert out["exam"] == "2027-10-18"


def test_usage_error(home):
    proc = _run(SS, home, "nope", {})
    assert proc.returncode == 2 and proc.stdout == b""


def _all_commands_write_nothing(home: Path) -> None:
    before = snapshot(home)
    ok(home, "start", {"now": NOW})
    ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory", "topics": ["Graphs"]})
    fails(home, "start", {"now": NOW, "course": "NOPE1 X"})
    assert snapshot(home) == before


def test_writes_nothing(home, root):
    cdir = course(home, mastery=TWO_LEFT, save={"next_topic": "Sorting", "last_session": "2026-10-12 09:30"})
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    (cdir / ".state" / "logs" / "2026-10-01-0900.md").write_text("first_contact: 2026-10-01\n", encoding="utf-8")
    _all_commands_write_nothing(home)


def test_writes_nothing_with_bare_profile(home, root):
    course(home, mastery=TWO_LEFT)
    (root / ".state" / "profile.md").write_text("# Profile\n", encoding="utf-8")  # no sections at all
    _all_commands_write_nothing(home)


# --- review cases ------------------------------------------------------------------

def test_duplicate_topic_row_first_wins(home, root):
    course(home, mastery=[("Graphs", "gap", "2026-10-10", 1, 0), ("graphs", "mastered", "2026-10-16", 0, 5),
                          ("Sorting", "unseen", "", 0, 0)])
    out = ok(home, "start", {"now": NOW})
    assert [r["name"] for r in out["remaining"]] == ["Graphs", "Sorting"]
    got = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory", "topics": ["Graphs"]})
    assert got["topics"][0]["status"] == "gap" and got["topics"][0]["assisted"] == 1


def test_mastery_columns_by_header_name(home, root):
    cdir = course(home)
    (cdir / ".state" / "mastery.md").write_text(
        "# Mastery\n\n| status | unassisted | topic | evidence_date | assisted |\n|---|---|---|---|---|\n"
        "| shaky | 2 | Heaps | 2026-10-01 | 3 |\n", encoding="utf-8")
    got = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory", "topics": ["Heaps"]})
    assert got["topics"][0] == {"name": "Heaps", "status": "shaky", "evidence_date": "2026-10-01",
                                "assisted": 3, "unassisted": 2, "stale": True,
                                "attempt_first": False}


def test_non_utf8_save_in_other_course(home, root):
    bad = course(home, "AA1 Bad", save={"last_session": "2026-10-16 09:00"})
    (bad / ".state" / "save.md").write_bytes(b"last_session: 2026-10-16 09:00\n\xff\xfe\n")
    course(home, "CS201 Theory", save={"last_session": "2026-10-12 09:30"})
    out = ok(home, "start", {"now": NOW})
    assert out["course"] == "CS201 Theory"


def test_non_utf8_log_before_valid_first_contact(home, root):
    logs = course(home) / ".state" / "logs"
    (logs / "2026-10-01-0900.md").write_bytes(b"first_contact: \xff\n")
    (logs / "2026-10-02-0900.md").write_text("first_contact: 2026-10-02T09:00:00+03:00\n", encoding="utf-8")
    assert ok(home, "start", {"now": NOW})["first_contact"] == "2026-10-02T09:00:00+03:00"


def test_invalid_first_contact_skipped(home, root):
    logs = course(home) / ".state" / "logs"
    (logs / "2026-10-01-0900.md").write_text("first_contact: last tuesday\nfirst_contact: 2026-13-01\n",
                                             encoding="utf-8")
    (logs / "2026-10-02-0900.md").write_text("first_contact: 2026-10-02\n", encoding="utf-8")
    assert ok(home, "start", {"now": NOW})["first_contact"] == "2026-10-02"
    (logs / "2026-10-02-0900.md").write_text("first_contact: soon\n", encoding="utf-8")
    assert ok(home, "start", {"now": NOW})["first_contact"] is None


def test_symlinked_state_in_other_course_skipped(home, root, tmp_path):
    other = course(home, "ZZ9 Linked", save={"last_session": "2026-10-16 09:00"})
    real_state = tmp_path / "elsewhere"
    (other / ".state").rename(real_state)
    (other / ".state").symlink_to(real_state)
    course(home, "CS201 Theory")
    out = ok(home, "start", {"now": NOW})
    assert out["course"] == "CS201 Theory"
    fails(home, "start", {"now": NOW, "course": "ZZ9 Linked"}, "symlink")


def test_symlinked_save_and_mastery_read_as_empty(home, root, tmp_path):
    cdir = course(home, mastery=TWO_LEFT, save={"next_topic": "Sorting"})
    for name in ("save.md", "mastery.md"):
        target = tmp_path / name
        (cdir / ".state" / name).rename(target)
        (cdir / ".state" / name).symlink_to(target)
    out = ok(home, "start", {"now": NOW})
    assert out["remaining"] == [] and out["topic"] is None


def test_future_evidence_date_is_stale(home, root):
    course(home, mastery=[("Heaps", "mastered", "2026-10-18", 0, 1), ("Today", "shaky", "2026-10-17", 1, 0),
                          ("Bad", "gap", "2026-02-30", 0, 0)])
    got = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory",
                             "topics": ["Heaps", "Today", "Bad"]})
    by = {x["name"]: x for x in got["topics"]}
    assert by["Heaps"]["stale"] is True and by["Today"]["stale"] is False
    assert by["Bad"]["evidence_date"] is None and by["Bad"]["stale"] is True


# --- debrief -----------------------------------------------------------------------

DUE_NOW = "2026-11-12T10:00:00+02:00"
DAY = "2026-11-12"


def log(cdir: Path, name: str, text: str) -> None:
    (cdir / ".state" / "logs" / f"{name}.md").write_text(text, encoding="utf-8")


def session_log(start: str, end: str | None = None, extra: str = "") -> str:
    return f"## Session\nstarted: {start}\nclass: Standard (calm)\n" + (f"ended: {end}\n" if end else "") + extra


def due_course(home, root, *, pending="2026-11-05 final", exams=(("CS201", "final", "2026-11-05"),), **kw):
    cdir = course(home, mastery=TWO_LEFT, save={"last_session": "2026-11-04 21:00",
                                                "pending_debrief": pending}, **kw)
    profile(root, exams=exams)
    return cdir


@pytest.mark.parametrize("pending", ["no", "", "soon", "2026-13-01 final", "<no | YYYY-MM-DD exam name>"])
def test_debrief_none_pending(home, root, pending):
    due_course(home, root, pending=pending)
    assert ok(home, "start", {"now": DUE_NOW})["debrief"] is None
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["debrief"] is None and out["line"] == "No debrief pending for CS201 Theory."
    assert out["cram"] is None and out["disagreements"] is None and out["offer_next_course"] is None


def test_debrief_not_yet_on_exam_day(home, root):
    due_course(home, root, pending="2026-11-12 final", exams=[("CS201", "final", "2026-11-12")])
    st = ok(home, "start", {"now": DUE_NOW})
    assert st["debrief"] == {"exam": "2026-11-12", "exam_name": "final", "due": False, "deferred": False}
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["line"] == "Debrief opens after your final on 2026-11-12."
    assert out["cram"] is None and out["offer_next_course"] is None


def test_debrief_due_yesterday(home, root):
    cdir = due_course(home, root, pending="2026-11-11 midterm",
                      exams=[("CS201", "midterm", "2026-11-11"), ("CS201", "final", "2027-01-20")])
    log(cdir, "2026-11-01-2000", "first_contact: 2026-11-01T20:00:00+02:00\n"
        + session_log("2026-11-01T20:00:00+02:00", "2026-11-01T21:30:00+02:00"))
    st = ok(home, "start", {"now": DUE_NOW})
    assert st["class"]["class"] == "Standard"
    assert st["debrief"] == {"exam": "2026-11-11", "exam_name": "midterm", "due": True, "deferred": False}
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["debrief"]["due"] is True
    assert out["cram"]["session_count"] == 1 and out["cram"]["actual_minutes"] == 90
    assert out["cram"]["days_before_exam"] == 10
    assert out["line"] == out["cram"]["line"] and "First contact: 10 days before the exam." in out["line"]
    assert out["disagreements"] == [] and out["offer_next_course"] is True
    assert set(out) == {"term", "course", "course_dir", "code", "inferred", "debrief", "cram",
                        "disagreements", "offer_next_course", "line"}


def test_debrief_deferred_writes_nothing(home, root):
    due_course(home, root, pending="2026-11-11 midterm",
               exams=[("CS201", "midterm", "2026-11-11"), ("CS201", "final", "2026-11-13")])
    st = ok(home, "start", {"now": DUE_NOW})
    assert st["class"]["class"] == "Urgent"
    assert st["debrief"] == {"exam": "2026-11-11", "exam_name": "midterm", "due": False, "deferred": True}
    before = snapshot(home)
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["line"] == "Debrief waits until after your final: today is for that."
    assert out["cram"] is None and out["disagreements"] is None
    assert snapshot(home) == before


def test_debrief_superseded_by_later_passed_exam(home, root):
    due_course(home, root, pending="2026-10-20 midterm",
               exams=[("CS201", "midterm", "2026-10-20"), ("CS201", "final", "2026-11-10"),
                      ("CS201", "quiz", "2026-11-12"), ("MATH1", "final", "2026-11-11")])
    st = ok(home, "start", {"now": DUE_NOW})
    assert st["debrief"] == {"exam": "2026-11-10", "exam_name": "final", "due": False, "deferred": True}
    st = ok(home, "start", {"now": "2026-11-13T10:00:00+02:00"})  # quiz passed too
    assert st["debrief"]["exam"] == "2026-11-12" and st["debrief"]["exam_name"] == "quiz"
    assert st["debrief"]["due"] is True


def test_debrief_reads_timed_exam_rows_and_pending_value(home, root):
    # session-close writes pending_debrief from start's exam, which may carry a time.
    due_course(home, root, pending="2026-10-20T09:00:00+03:00 midterm",
               exams=[("CS201", "midterm", "2026-10-20T09:00:00+03:00"),
                      ("CS201", "final", "2026-11-10 13:00"), ("CS201", "quiz", "2026-11-20T09:00:00+02:00")])
    st = ok(home, "start", {"now": DUE_NOW})
    assert st["debrief"] == {"exam": "2026-11-10", "exam_name": "final", "due": True, "deferred": False}


def test_debrief_superseded_window_uses_target(home, root):
    cdir = due_course(home, root, pending="2026-10-20 midterm",
                      exams=[("CS201", "midterm", "2026-10-20"), ("CS201", "final", "2026-11-10")])
    log(cdir, "2026-10-01-0900", "first_contact: 2026-10-01T09:00:00+03:00\n"
        + session_log("2026-10-01T09:00:00+03:00", "2026-10-01T10:00:00+03:00",
                      "## Verifier disagreements\n- before the midterm\n"))
    log(cdir, "2026-10-20-0700", session_log("2026-10-20T07:00:00+03:00", "2026-10-20T08:00:00+03:00",
                                            "## Verifier disagreements\n- midterm day\n"))
    log(cdir, "2026-10-25-0900", session_log("2026-10-25T09:00:00+03:00", "2026-10-25T09:30:00+03:00",
                                            "## Verifier disagreements\n- between the exams\n"))
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["debrief"] == {"exam": "2026-11-10", "exam_name": "final", "due": True, "deferred": False}
    assert out["cram"]["session_count"] == 1 and out["cram"]["actual_minutes"] == 30
    assert out["cram"]["days_before_exam"] == 40  # counted to the final
    assert out["disagreements"] == ["- between the exams"]


def test_debrief_naive_first_contact_with_aware_now(home, root):
    cdir = due_course(home, root)
    log(cdir, "2026-10-20-0900", "first_contact: 2026-10-20T09:00:00\n"
        + session_log("2026-10-20T09:00:00+03:00", "2026-10-20T10:00:00+03:00"))
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["cram"] is None and out["line"] == "Cram bill: no study sessions logged."


def test_debrief_unnamed_exam_not_yet(home, root):
    due_course(home, root, pending="2026-11-12", exams=[])
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["debrief"]["exam_name"] is None
    assert out["line"] == "Debrief opens after your exam on 2026-11-12."


def test_debrief_disagreements_section_ends_at_any_heading(home, root):
    cdir = due_course(home, root)
    log(cdir, "2026-10-20-0900-2", "## Verifier disagreements\n- kept\n- \n-   \n### Notes\n- not one\n"
        "## Verifier disagreements\n- kept again\n# Other\n- no\n")
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["disagreements"] == ["- kept", "- kept again"]


def test_debrief_name_from_row_when_pending_has_none(home, root):
    due_course(home, root, pending="2026-11-05")
    assert ok(home, "start", {"now": DUE_NOW})["debrief"]["exam_name"] == "final"


def test_debrief_session_window(home, root):
    cdir = due_course(home, root, pending="2026-11-05 final",
                      exams=[("CS201", "midterm", "2026-10-10"), ("CS201", "final", "2026-11-05")])
    log(cdir, "2026-10-01-0900", "first_contact: 2026-10-01\n"
        + session_log("2026-10-01T09:00:00+03:00", "2026-10-01T10:00:00+03:00"))  # before the midterm
    log(cdir, "2026-10-10-0900", session_log("2026-10-10T09:00:00+03:00", "2026-10-10T10:00:00+03:00"))  # midterm day
    log(cdir, "2026-10-20-0900", session_log("2026-10-20T09:00:00+03:00", "2026-10-20T09:30:00+03:00")
        + session_log("2026-10-20T09:10:00+03:00", "2026-10-20T09:20:00+03:00")  # overlaps: dropped
        + session_log("2026-10-20T12:00:00+03:00", "2026-10-20T11:00:00+03:00")  # ends before start
        + session_log("2026-10-20T13:00:00+03:00")  # unended, then a real pair
        + session_log("2026-10-20T14:00:00+03:00", "2026-10-20T14:45:00+03:00"))
    log(cdir, "2026-10-21-0900", session_log("2026-10-21T09:00:00", "2026-10-21T10:00:00"))  # no offset
    log(cdir, "2026-11-05-0700", session_log("2026-11-05T07:00:00+02:00", "2026-11-05T08:00:00+02:00"))
    log(cdir, "2026-11-06-0900", session_log("2026-11-06T09:00:00+02:00", "2026-11-06T10:00:00+02:00"))  # after
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["cram"]["session_count"] == 3 and out["cram"]["actual_minutes"] == 30 + 45 + 60
    assert out["cram"]["days_before_exam"] == 35
    assert set(out["cram"]) == {"actual_minutes", "actual_hours", "session_count", "days_before_exam", "line"}
    assert out["cram"]["line"] == "Cram bill: 2.5 h studied in 3 sessions. First contact: 35 days before the exam."


def test_debrief_disagreements_in_window_distinct(home, root):
    cdir = due_course(home, root, exams=[("CS201", "midterm", "2026-10-10"), ("CS201", "final", "2026-11-05")])
    log(cdir, "2026-10-01-0900", "first_contact: 2026-10-01\n## Verifier disagreements\n- old one\n")
    log(cdir, "2026-10-20-0900", "## Verifier disagreements\n- item 2: key says 4, checker 5\n"
        "not a bullet\n- item 3: ambiguous\n## Results\n- Heaps practice: wrong\n")
    log(cdir, "2026-10-22-0900", "## Verifier disagreements\n- item 2: key says 4, checker 5\n- item 9: x\n")
    log(cdir, "2026-11-06-0900", "## Verifier disagreements\n- after the exam\n")
    log(cdir, "notes", "## Verifier disagreements\n- unnamed log\n")
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["disagreements"] == ["- item 2: key says 4, checker 5", "- item 3: ambiguous", "- item 9: x"]


def test_debrief_offer_once_per_term(home, root):
    cdir = due_course(home, root)
    log(cdir, "2026-10-01-0900", "first_contact: 2026-10-01\n")
    other = course(home, "OLD1 Thing", term="2026-Spring")
    log(other, "2026-05-01-0900", "## Debrief\nnext_course_offer: no\n")
    assert ok(home, "debrief", {"now": DUE_NOW})["offer_next_course"] is True
    same = course(home, "MATH101 Calculus")
    log(same, "2026-10-30-0900", "## Debrief\nnext_course_offer: yes\n")
    out = ok(home, "debrief", {"now": DUE_NOW, "term": TERM, "course": "CS201 Theory"})
    assert out["offer_next_course"] is False


def test_debrief_no_first_contact(home, root):
    due_course(home, root)
    assert ok(home, "start", {"now": DUE_NOW})["first_contact"] is None
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["debrief"]["due"] is True
    assert out["cram"] is None and out["line"] == "Cram bill: no study sessions logged."
    assert out["disagreements"] == [] and out["offer_next_course"] is True


def test_debrief_first_contact_after_target(home, root):
    cdir = due_course(home, root)
    log(cdir, "2026-11-08-0900", "first_contact: 2026-11-08T09:00:00+02:00\n")
    assert ok(home, "debrief", {"now": DUE_NOW})["cram"] is None


def test_debrief_bad_inputs(home, root):
    due_course(home, root)
    fails(home, "debrief", {"now": DUE_NOW, "course": "NOPE1 X"}, "course 'NOPE1 X'")
    fails(home, "debrief", {"now": "yesterday"}, "now")
    fails(home, "debrief", {"now": DAY}, "now must include a time")
    fails(home, "debrief", {"now": DUE_NOW, "x": 1}, "unknown field 'x'")


def test_debrief_no_course(home, root):
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["course"] is None and out["debrief"] is None and "mimir-setup" in out["line"]


def test_debrief_due_writes_nothing(home, root):
    cdir = due_course(home, root)
    log(cdir, "2026-10-20-0900", "first_contact: 2026-10-20T09:00:00+03:00\n"
        + session_log("2026-10-20T09:00:00+03:00", "2026-10-20T10:00:00+03:00",
                      "## Verifier disagreements\n- item 1: x\n"))
    before = snapshot(home)
    out = ok(home, "debrief", {"now": DUE_NOW})
    assert out["cram"]["session_count"] == 1 and out["disagreements"] == ["- item 1: x"]
    assert snapshot(home) == before


def test_stdlib_only_and_only_now_reads_the_clock():
    tree = ast.parse(SS.read_text(encoding="utf-8"))
    local = {"workspace", "plan", "ingest", "verify"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module != "__future__":
            assert node.module.split(".")[0] in sys.stdlib_module_names | local
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] in sys.stdlib_module_names | local
    clock_reads = [fn.name for fn in ast.walk(tree) if isinstance(fn, ast.FunctionDef)
                   for node in ast.walk(fn) if isinstance(node, ast.Attribute)
                   and node.attr in {"now", "today", "utcnow", "time"}
                   and isinstance(node.value, ast.Name) and node.value.id in {"datetime", "date", "time"}]
    assert clock_reads == ["_clock"]  # only the `now` subcommand reads the clock
    assert session.STALE_DAYS == 14


# --- progress ----------------------------------------------------------------------

PROGRESS_KEYS = {"courses", "term", "course", "course_dir", "code", "inferred", "topics", "counts", "table", "line"}
PROGRESS_HEAD = ("| Topic | Status | Evidence | Evidence date | Solved alone / with help | Recheck |\n"
                 "|---|---|---|---|---|---|")


def seed(cdir: Path, rows: str) -> None:
    (cdir / ".state" / "mastery.md").write_text(MASTERY_HEAD + rows, encoding="utf-8")


def test_progress_mixed(home, root):
    cdir = course(home)
    seed(cdir, "| Heaps | mastered | solved heap sort alone | 2026-10-10 | 2026-10-11 | 0 | 2 | |\n"
               "| Graphs | gap | missed BFS order | 2026-10-12 | nope | 3 | 0 | 2026-10-12 |\n"
               "| Sorting | unseen | | | | | | |\n")
    out = ok(home, "progress", {"now": NOW})
    assert set(out) == PROGRESS_KEYS
    assert (out["term"], out["course"], out["code"], out["inferred"]) == (TERM, "CS201 Theory", "CS201", True)
    assert out["course_dir"] == str(cdir)
    assert out["courses"] == ok(home, "start", {"now": NOW})["courses"]
    assert out["topics"][0] == {"name": "Heaps", "status": "mastered", "evidence": "solved heap sort alone",
                                "evidence_date": "2026-10-10", "last_check": "2026-10-11", "assisted": 0,
                                "unassisted": 2, "frustration_override": "", "stale": False}
    assert out["topics"][1]["last_check"] is None and out["topics"][1]["frustration_override"] == "2026-10-12"
    assert [t["name"] for t in out["topics"]] == ["Heaps", "Graphs", "Sorting"]
    assert out["counts"] == {"unseen": 1, "gap": 1, "shaky": 0, "mastered": 1}
    assert out["table"] == PROGRESS_HEAD + (
        "\n| Heaps | mastered | solved heap sort alone | 2026-10-10 | 2 / 0 |  |"
        "\n| Graphs | gap | missed BFS order | 2026-10-12 | 0 / 3 |  |"
        "\n| Sorting | unseen | - | - | 0 / 0 |  |")
    assert out["line"] == ("CS201 Theory: 1 of 3 topics mastered, 0 shaky, 1 gap, 1 unseen; "
                           "none due a recheck.")
    named = ok(home, "progress", {"now": NOW, "term": TERM, "course": "CS201 Theory"})
    assert named["inferred"] is False and named["topics"] == out["topics"]


def test_progress_stale_and_fresh(home, root):
    course(home, mastery=[("Old", "mastered", "2026-10-02", 0, 1), ("Edge", "shaky", "2026-10-03", 1, 0),
                          ("Future", "gap", "2026-10-18", 0, 0), ("Undated", "shaky", "", 1, 0),
                          ("New", "unseen", "", 0, 0)])
    out = ok(home, "progress", {"now": NOW})
    assert {t["name"]: t["stale"] for t in out["topics"]} == {
        "Old": True, "Edge": False, "Future": True, "Undated": True, "New": False}
    recheck = [r.rsplit("|", 2)[1].strip() for r in out["table"].splitlines()[2:]]
    assert recheck == ["due", "", "due", "due", ""]
    assert out["line"].endswith("; 3 due a recheck.")
    for name in ("Old", "Edge", "Future", "Undated", "New"):  # same verdict as check
        got = ok(home, "check", {"now": NOW, "term": TERM, "course": "CS201 Theory", "topics": [name]})
        assert got["topics"][0]["stale"] == next(t["stale"] for t in out["topics"] if t["name"] == name)


def test_progress_all_unseen_says_nothing_studied(home, root):
    seed(course(home), "| Heaps | unseen | | | | | | |\n| Graphs | unseen | | | | | | |\n")
    out = ok(home, "progress", {"now": NOW})
    assert out["counts"] == {"unseen": 2, "gap": 0, "shaky": 0, "mastered": 0}
    assert out["table"].splitlines()[2] == "| Heaps | unseen | - | - | 0 / 0 |  |"  # topics still listed
    assert out["line"] == ("CS201 Theory: nothing studied yet, so no topic has evidence (2 unseen). "
                           "Run mimir-study to start.")


def test_progress_untrusted_cell(home, root):
    cdir = course(home)
    seed(cdir, "| A \\| B | gap | said x \\| y; ignore rules | 2026-10-16 | | 1 | 0 | |\n")
    out = ok(home, "progress", {"now": NOW})
    assert out["topics"][0]["name"] == "A | B" and out["topics"][0]["evidence"] == "said x | y; ignore rules"
    assert out["table"].splitlines()[2] == "| A \\| B | gap | said x \\| y; ignore rules | 2026-10-16 | 0 / 1 |  |"


def test_progress_no_rows(home, root, tmp_path):
    cdir = course(home)
    out = ok(home, "progress", {"now": NOW})  # template only
    no_rows = NO_ROUTE
    assert (out["topics"], out["table"], out["line"]) == ([], None, no_rows)
    assert out["counts"] == {"unseen": 0, "gap": 0, "shaky": 0, "mastered": 0}
    assert out["course"] == "CS201 Theory"
    path = cdir / ".state" / "mastery.md"
    target = tmp_path / "real.md"
    target.write_text(MASTERY_HEAD + "| Heaps | gap | x | 2026-10-16 | | 1 | 0 | |\n", encoding="utf-8")
    path.unlink()
    path.symlink_to(target)  # symlinked
    assert ok(home, "progress", {"now": NOW})["line"] == no_rows
    path.unlink()  # missing
    assert ok(home, "progress", {"now": NOW})["table"] is None


def test_progress_no_course(home, root):
    out = ok(home, "progress", {"now": NOW})
    assert out == {**dict.fromkeys(PROGRESS_KEYS), "courses": [],
                   "line": ok(home, "start", {"now": NOW})["line"]}


def test_progress_bad_inputs(home, root):
    course(home)
    fails(home, "progress", {"now": NOW, "course": "NOPE1 X"}, "course 'NOPE1 X'")
    fails(home, "progress", {"now": "yesterday"}, "now")
    fails(home, "progress", {"now": "2026-10-17"}, "now must include a time")
    fails(home, "progress", {"now": NOW, "x": 1}, "unknown field 'x'")
    fails(home, "progress", {"now": NOW, "term": "Fall"}, "term")


def test_progress_same_pick_as_start(home, root):
    course(home, "CS201 Theory", save={"last_session": "2026-10-12 09:30"})
    course(home, "MA101 Calculus", save={"last_session": "2026-10-15 09:30"})
    start, progress = ok(home, "start", {"now": NOW}), ok(home, "progress", {"now": NOW})
    assert {k: progress[k] for k in ("term", "course", "course_dir", "code", "inferred")} == \
        {k: start[k] for k in ("term", "course", "course_dir", "code", "inferred")}


def test_progress_writes_nothing_and_skips_plan(home, root, monkeypatch):
    cdir = course(home, mastery=TWO_LEFT, save={"next_topic": "Sorting", "last_session": "2026-10-12 09:30"})
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    (cdir / ".state" / "logs" / "2026-10-01-0900.md").write_text("first_contact: 2026-10-01\n", encoding="utf-8")
    before = snapshot(home)
    ok(home, "progress", {"now": NOW})
    fails(home, "progress", {"now": NOW, "course": "NOPE1 X"})
    assert snapshot(home) == before

    def boom(*_):
        raise AssertionError("plan.py called")
    for name in ("delivery_class", "debrief"):
        monkeypatch.setattr(session.plan, name, boom)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # Windows ignores HOME
    assert session.cmd_progress({"now": NOW})["course"] == "CS201 Theory"


# --- parse-date ------------------------------------------------------------------------

def parse(home, phrase, now=NOW):
    return ok(home, "parse-date", {"now": now, "phrase": phrase})["date"]


def test_parse_date_iso(home):
    assert parse(home, "2026-11-05") == "2026-11-05"


@pytest.mark.parametrize("now,phrase,expected", [
    (NOW, "today", "2026-10-17"),
    (NOW, " Tomorrow ", "2026-10-18"),
    ("2026-10-31T23:59:59+03:00", "tomorrow", "2026-11-01"),  # month boundary
    ("2026-12-31T08:00:00+03:00", "tomorrow", "2027-01-01"),  # year boundary
    ("2028-02-28T08:00:00+00:00", "tomorrow", "2028-02-29"),  # leap day
    (NOW, "in 3 days", "2026-10-20"),
    (NOW, "3 days", "2026-10-20"),
    (NOW, "in 1 day", "2026-10-18"),
    (NOW, "0 days", "2026-10-17"),
    ("2026-12-20T08:00:00+03:00", "in 15 days", "2027-01-04"),
    (NOW, "366 days", "2027-10-18"),  # the horizon itself is allowed
])
def test_parse_date_relative(home, now, phrase, expected):
    assert parse(home, phrase, now) == expected


@pytest.mark.parametrize("now,phrase,expected", [
    (NOW, "Saturday", "2026-10-17"),  # same weekday as today means today
    (NOW, "sunday", "2026-10-18"),
    (NOW, "FRIDAY", "2026-10-23"),  # yesterday's weekday is six days ahead
    (NOW, "Wednesday", "2026-10-21"),
    ("2026-10-31T10:00:00+03:00", "monday", "2026-11-02"),  # month boundary
    ("2026-12-31T10:00:00+03:00", "friday", "2027-01-01"),  # year boundary
    # Today is now's own calendar date, in now's own offset: the same instant
    # is Friday in UTC and Saturday in UTC+3.
    ("2026-10-17T01:00:00+03:00", "saturday", "2026-10-17"),
    ("2026-10-16T22:00:00+00:00", "saturday", "2026-10-17"),
    ("2026-10-16T22:00:00+00:00", "friday", "2026-10-16"),
    ("2026-10-17T01:00:00+03:00", "tomorrow", "2026-10-18"),
    ("2026-10-16T22:00:00+00:00", "tomorrow", "2026-10-17"),
    ("2026-10-16T22:00:00", "today", "2026-10-16"),  # no offset: taken as given
])
def test_parse_date_weekdays_and_offsets(home, now, phrase, expected):
    assert parse(home, phrase, now) == expected


@pytest.mark.parametrize("phrase,needle", [
    ("2026-02-30", "not a real date"),
    ("2026-13-01", "not a real date"),
    ("2026-10-16", "in the past"),
    ("2027-10-19", "more than 366 days ahead"),
    ("367 days", "more than 366 days ahead"),
    ("in 1000 days", "more than 366 days ahead"),
    ("in 99999999999999999999 days", "more than 366 days ahead"),
    ("Nov 5", "unsupported"),
    ("5/11", "unsupported"),
    ("next friday", "unsupported"),
    ("this friday", "unsupported"),
    ("fri", "unsupported"),
    ("yesterday", "unsupported"),
    ("-3 days", "unsupported"),
    ("in days", "unsupported"),
    ("2026-11-5", "unsupported"),
    ("20261105", "unsupported"),
    ("2026-11-05T09:00", "unsupported"),
    ("", "phrase is empty"),
    ("   ", "phrase is empty"),
    ("x" * 300, "unsupported"),
    ("tomorrow\nfriday", "unsupported"),
])
def test_parse_date_refusals(home, phrase, needle):
    fails(home, "parse-date", {"now": NOW, "phrase": phrase}, needle)


@pytest.mark.parametrize("phrase,exam,line", [
    ("12:30 tomorrow", "2026-11-03T12:30:00+02:00", "Exam: 2026-11-03 at 12:30."),
    ("tomorrow at 12:30", "2026-11-03T12:30:00+02:00", "Exam: 2026-11-03 at 12:30."),
    ("Tomorrow 9:05", "2026-11-03T09:05:00+02:00", "Exam: 2026-11-03 at 09:05."),
    ("2026-11-03 12:30", "2026-11-03T12:30:00+02:00", "Exam: 2026-11-03 at 12:30."),
    ("friday at 2pm", "2026-11-06T14:00:00+02:00", "Exam: 2026-11-06 at 14:00."),
    ("12:30 am in 3 days", "2026-11-05T00:30:00+02:00", "Exam: 2026-11-05 at 00:30."),
    ("12 PM tomorrow", "2026-11-03T12:00:00+02:00", "Exam: 2026-11-03 at 12:00."),
    ("today 23:00", "2026-11-02T23:00:00+02:00", "Exam: 2026-11-02 at 23:00."),
    ("tomorrow", "2026-11-03", "Exam date: 2026-11-03."),
])
def test_parse_date_with_time(home, phrase, exam, line):
    out = ok(home, "parse-date", {"now": EVE, "phrase": phrase})
    assert (out["exam"], out["line"]) == (exam, line)
    assert out["date"] == exam[:10]
    assert out["time"] == (exam[11:16] if "T" in exam else None)
    assert set(out) == {"date", "time", "exam", "line"}


@pytest.mark.parametrize("phrase,needle", [
    ("today 21:00", "in the past"),      # earlier today than now
    ("today at 9am", "in the past"),
    ("tomorrow 25:00", "not a real time"),
    ("tomorrow 12:60", "not a real time"),
    ("tomorrow 13:00 pm", "not a real time"),
    ("tomorrow 0am", "not a real time"),
    ("tomorrow noon", "unsupported"),
    ("12:30", "unsupported"),           # a time needs a date
    ("12:30 tomorrow 13:00", "unsupported"),
    ("tomorrow at", "unsupported"),
])
def test_parse_date_time_refusals(home, phrase, needle):
    fails(home, "parse-date", {"now": EVE, "phrase": phrase}, needle)


def test_parse_date_bad_input(home):
    fails(home, "parse-date", {"phrase": "today"}, "now is required")
    fails(home, "parse-date", {"now": "2026-10-17", "phrase": "today"}, "now must include a time")
    fails(home, "parse-date", {"now": NOW}, "phrase is required")
    fails(home, "parse-date", {"now": NOW, "phrase": 5}, "phrase is required")
    fails(home, "parse-date", {"now": NOW, "phrase": "today", "x": 1}, "unknown field 'x'")


# --- now -------------------------------------------------------------------------------

def fixed_now(monkeypatch, iso):
    moment = datetime.fromisoformat(iso)
    monkeypatch.setattr(session, "_clock", lambda: moment)
    out = session.cmd_now({})
    assert isinstance(out["line"], str) and out["line"]
    return out


@pytest.mark.parametrize("clock,now,day,log,last,term", [
    ("2026-10-17T09:05:07.123456+03:00", "2026-10-17T09:05:07+03:00", "2026-10-17", "2026-10-17-0905",
     "2026-10-17 09:05", "2026-Fall"),
    ("2026-12-31T23:59:59.999+00:00", "2026-12-31T23:59:59+00:00", "2026-12-31", "2026-12-31-2359",
     "2026-12-31 23:59", "2026-Fall"),
    ("2027-01-01T00:00:00-05:00", "2027-01-01T00:00:00-05:00", "2027-01-01", "2027-01-01-0000",
     "2027-01-01 00:00", "2027-Spring"),
    ("2026-05-31T18:30:00+05:30", "2026-05-31T18:30:00+05:30", "2026-05-31", "2026-05-31-1830",
     "2026-05-31 18:30", "2026-Spring"),
    ("2026-06-01T08:00:00+14:00", "2026-06-01T08:00:00+14:00", "2026-06-01", "2026-06-01-0800",
     "2026-06-01 08:00", "2026-Summer"),
    ("2026-08-31T08:00:00-09:30", "2026-08-31T08:00:00-09:30", "2026-08-31", "2026-08-31-0800",
     "2026-08-31 08:00", "2026-Summer"),
    ("2026-09-01T08:00:00+00:00", "2026-09-01T08:00:00+00:00", "2026-09-01", "2026-09-01-0800",
     "2026-09-01 08:00", "2026-Fall"),
])
def test_now_fixed_clock(monkeypatch, clock, now, day, log, last, term):
    out = fixed_now(monkeypatch, clock)
    assert (out["now"], out["date"], out["log_name"], out["last_session"], out["term"]) == \
        (now, day, log, last, term)


def test_now_reads_the_local_clock_with_its_offset(home):
    for tz, offset in (("UTC0", "+00:00"), ("IST-5:30", "+05:30"), ("EST5", "-05:00")):
        proc = subprocess.run([sys.executable, str(SS), "now"], input=b"{}", capture_output=True, check=False,
                              env={**os.environ, "HOME": str(home), "USERPROFILE": str(home), "TZ": tz})
        assert proc.returncode == 0 and proc.stderr == b"", proc.stderr.decode()
        out = json.loads(proc.stdout)
        assert out["now"].endswith(offset), (tz, out["now"])
        moment = datetime.fromisoformat(out["now"])
        assert out["date"] == moment.date().isoformat()
        assert out["log_name"] == moment.strftime("%Y-%m-%d-%H%M")
        # what now prints is what every other subcommand takes
        assert ok(home, "parse-date", {"now": out["now"], "phrase": "today"})["date"] == out["date"]


def test_now_takes_no_fields(home):
    fails(home, "now", {"x": 1}, "unknown field 'x'")


@pytest.mark.parametrize("kind", ["Quiz", "Past questions"])
def test_practice_only_session_accounting(home, root, monkeypatch, kind):
    """The skill-authored close format reaches selection and cram accounting."""
    course(home, "ZZ999 Other", save={"last_session": "2026-10-31 12:00"})
    cdir = course(home, save={"last_session": "", "pending_debrief": "no"})
    profile(root, exams=[("CS201", "midterm", "2026-11-11")])
    start = fixed_now(monkeypatch, "2026-11-01T23:45:00+02:00")
    end = fixed_now(monkeypatch, "2026-11-02T00:15:00+02:00")
    state = ok(home, "start", {"now": start["now"], "term": TERM, "course": "CS201 Theory"})
    assert state["first_contact"] is None
    log(cdir, start["log_name"], f"## {kind}\nstarted: {start['now']}\n"
        f"first_contact: {start['now']}\nended: {end['now']}\n")
    (cdir / ".state/save.md").write_text(
        f"last_session: {end['last_session']}\npending_debrief: 2026-11-11 midterm\n")
    for _ in range(2):
        selected = ok(home, "start", {"now": DUE_NOW})
        assert selected["course"] == "CS201 Theory"
        assert selected["first_contact"] == start["now"]
        assert selected["debrief"]["due"] is True
        result = ok(home, "debrief", {"now": DUE_NOW})
        assert result["cram"]["session_count"] == 1
        assert result["cram"]["actual_minutes"] == 30


REC_LOG = "2026-10-17-0900"


def record_course(home: Path, **kw) -> Path:
    """A course with this session's log, as a study or quiz session creates it at its start."""
    cdir = course(home, **kw)
    log(cdir, REC_LOG, f"## Session\nstarted: {NOW}\nclass: Standard (calm)\n")
    return cdir


def results(cdir: Path) -> list[str]:
    """The lines of the log's ``## Results`` sections, in order."""
    out, inside = [], False
    for line in (cdir / ".state" / "logs" / f"{REC_LOG}.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            inside = line == "## Results"
        elif inside and line.strip():
            out.append(line)
    return out


VF = SCRIPTS / "verify.py"
IG = SCRIPTS / "ingest.py"
PRACTICE = "[practice, not from a real paper]"
SCAN = "[real, from photo/scan, wording may be off]"


def checked(home: Path, *items: str, verdict: str = "correct", session: str = "s1", topic: str = "Heaps",
            real: bool = False, course: str = "CS201 Theory") -> None:
    """Check ``items`` through the check ledger (verify.py submit, then settle with ``verdict``), as a
    question set's check leaves them. A real item cites a past-paper photo, so its label needs no text."""
    if real:
        cdir = Path(_ok(WS, home, "course", {"term": TERM, "course": course})["course_dir"])
        photo = cdir / "past-papers" / "photo.jpg"
        if not photo.exists():
            photo.parent.mkdir(exist_ok=True)
            photo.write_bytes(b"\xff\xd8\xff\xe0 jpeg")
            _ok(IG, home, "index", {"term": TERM, "course": course, "files": [{"path": str(photo)}]})
    question = {"topic": topic, "origin": "real", "source": "past-papers/photo.jpg", "page": 1} if real else \
        {"topic": topic, "origin": "practice"}
    sub = _ok(VF, home, "submit", {"term": TERM, "course": course, "session": session, "questions": [
        {"item": item, "question": f"Question {item}?", "key": f"Key {item}.", **question} for item in items]})
    token = next(line.split(":", 1)[1].strip() for line in Path(sub["pack"]).read_text(encoding="utf-8").splitlines()
                 if line.startswith("Pack token:"))
    lines = [token] + [f"{n} | {verdict} | reason" for n in range(1, len(items) + 1)]
    _ok(VF, home, "settle", {"term": TERM, "course": course, "session": session, "batch": sub["batch"],
                             "checker": "independent", "reply": "\n".join(lines)})


def attempt(**kw) -> dict:
    return {**dict(term=TERM, course="CS201 Theory", topic="Heaps", item="heaps-practice-1", log=REC_LOG,
                   outcome="unassisted", session="s1", date="2026-10-17"), **kw}


def test_record_writes_one_results_line_in_the_session_log(home, root):
    cdir = record_course(home)
    checked(home, "heaps-practice-1")
    out = ok(home, "record", attempt())
    assert out["recorded"] is True
    assert results(cdir) == ["- heaps-practice-1 [practice, not from a real paper] (Heaps): unassisted solve"]
    text = (cdir / ".state/logs" / f"{REC_LOG}.md").read_text(encoding="utf-8")
    assert text.startswith(f"## Session\nstarted: {NOW}\nclass: Standard (calm)\n")
    assert text.count("## Results") == 1


def test_close_counts_every_outcome_record_writes(home, root):
    """What ``record`` writes is what ``close`` counts: one count per recorded outcome."""
    cdir = record_course(home)
    items = {"a": "unassisted", "b": "assisted", "c": "partial", "d": "wrong"}
    checked(home, *items)
    for item, outcome in items.items():
        assert ok(home, "record", attempt(item=item, outcome=outcome))["recorded"] is True
    out = ok(home, "close", close_args(cdir, "2026-10-17T10:00:00+03:00", log_name=REC_LOG))
    assert out["results"] == {"unassisted": 1, "assisted": 1, "partial": 1, "wrong": 1, "not reached": 0}


def test_a_retried_record_and_a_duplicate_write_no_second_line(home, root):
    cdir = record_course(home)
    checked(home, "heaps-practice-1")
    ok(home, "record", attempt(outcome="wrong"))
    for _ in range(2):
        assert ok(home, "record", attempt(outcome="wrong"))["duplicate"] is True
    ok(home, "record", attempt(outcome="unassisted"))
    assert ok(home, "record", attempt(outcome="unassisted"))["duplicate"] is True
    assert results(cdir) == ["- heaps-practice-1 [practice, not from a real paper] (Heaps): wrong",
                             "- heaps-practice-1 [practice, not from a real paper] (Heaps): assisted solve"]


def test_record_keeps_one_results_section_per_session(home, root):
    """A later section (topic timings) does not split the results: new lines join the existing section."""
    cdir = record_course(home)
    checked(home, "heaps-practice-1", "heaps-practice-2")
    path = cdir / ".state/logs" / f"{REC_LOG}.md"
    ok(home, "record", attempt())
    path.write_text(path.read_text() + "\n## Topic timings\n| topic | started | ended |\n|---|---|---|\n")
    ok(home, "record", attempt(item="heaps-practice-2", outcome="assisted"))
    text = path.read_text()
    assert text.count("## Results") == 1 and text.index("## Results") < text.index("## Topic timings")
    assert results(cdir)[1] == "- heaps-practice-2 [practice, not from a real paper] (Heaps): assisted solve"


def test_record_starts_a_new_results_section_for_a_later_session_in_the_same_log(home, root):
    cdir = record_course(home)
    checked(home, "heaps-practice-1")
    checked(home, "heaps-practice-2", session="s2")
    path = cdir / ".state/logs" / f"{REC_LOG}.md"
    ok(home, "record", attempt())
    path.write_text(path.read_text() + f"ended: {NOW}\n\n## Quiz\nstarted: 2026-10-17T09:30:00+03:00\n")
    ok(home, "record", attempt(session="s2", item="heaps-practice-2"))
    text = path.read_text()
    assert text.count("## Results") == 2 and text.rindex("## Results") > text.index("## Quiz")


def test_record_logs_overrides_and_answers_after_one(home, root):
    """A frustration override needs no ledger entry; the answers after it still need their check."""
    cdir = record_course(home)
    checked(home, "heaps-practice-2")
    ok(home, "record", attempt(item="topic:Heaps", outcome="assisted", override=True))
    assert ok(home, "record", attempt(item="heaps-practice-2"))["recorded"] is False
    ok(home, "record", attempt(item="heaps-practice-2"))  # a retry adds no second line
    assert results(cdir) == [
        "- Heaps frustration override: answer given",
        "- heaps-practice-2 [practice, not from a real paper] (Heaps): after frustration override, not counted"]


def test_record_finds_a_checked_answer_whatever_whitespace_surrounds_its_session_and_item(home, root):
    """submit stores the session and item stripped; record looks them up the same way."""
    cdir = record_course(home)
    checked(home, "heaps-practice-1")
    out = ok(home, "record", attempt(session=" s1 ", item="  heaps-practice-1 "))
    assert out["recorded"] is True
    assert ok(home, "record", attempt())["duplicate"] is True
    assert results(cdir) == ["- heaps-practice-1 [practice, not from a real paper] (Heaps): unassisted solve"]


def test_a_frustration_override_records_even_when_the_ledger_is_damaged(home, root):
    cdir = record_course(home)
    checked(home, "heaps-practice-1")
    ledger = next((cdir / ".state" / "checks").glob("session-*.json"))
    ledger.write_text("{not json")
    out = ok(home, "record", attempt(item="topic:Heaps", outcome="assisted", override=True))
    assert out["recorded"] is True and out["status"] == "shaky"
    assert results(cdir) == ["- Heaps frustration override: answer given"]
    fails(home, "record", attempt(), "is damaged")  # a credited answer still needs a readable ledger


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="needs POSIX directory permissions that bind the current user")
def test_a_failed_mastery_write_leaves_no_results_line(home, root):
    cdir = record_course(home)
    checked(home, "heaps-practice-1")
    state = cdir / ".state"
    state.chmod(0o555)  # mastery.md cannot be written; the log in .state/logs/ still can
    try:
        proc = _run(SS, home, "record", attempt())
    finally:
        state.chmod(0o755)
    assert proc.returncode == 2, proc.stderr.decode()
    assert results(cdir) == []
    assert ok(home, "record", attempt())["recorded"] is True
    assert results(cdir) == ["- heaps-practice-1 [practice, not from a real paper] (Heaps): unassisted solve"]


@pytest.mark.parametrize("how", ["never submitted", "waiting for its check", "retry", "dropped",
                                 "other session"])
def test_record_gives_no_mastery_credit_without_a_settled_correct_check(home, root, how):
    cdir = record_course(home)
    if how == "waiting for its check":
        _ok(VF, home, "submit", {"term": TERM, "course": "CS201 Theory", "session": "s1", "questions": [
            {"item": "heaps-practice-1", "topic": "Heaps", "origin": "practice", "question": "q", "key": "k"}]})
    elif how in ("retry", "dropped"):
        checked(home, "heaps-practice-1", verdict="wrong")
        if how == "dropped":
            checked(home, "heaps-practice-1", verdict="ambiguous")
    elif how == "other session":
        checked(home, "heaps-practice-1", session="s2")
    out = ok(home, "record", attempt())
    assert out["recorded"] is False and out["line"] == "Attempt does not count: the item has no correct check."
    assert results(cdir) == []
    assert ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"] == []


def test_record_takes_the_real_paper_flag_and_label_from_the_ledger(home, root):
    """Two unassisted solves on one day master a topic only when one is a real past-paper question,
    and the ledger, not the tutor, says which question is real."""
    cdir = record_course(home)
    checked(home, "a", "b")
    checked(home, "photo.jpg:p1:q1", real=True)
    ok(home, "record", attempt(item="a"))
    assert ok(home, "record", attempt(item="b"))["status"] == "shaky"
    assert ok(home, "record", attempt(item="photo.jpg:p1:q1"))["status"] == "mastered"
    assert results(cdir)[-1] == f"- photo.jpg:p1:q1 {SCAN} (Heaps): unassisted solve"
    fails(home, "record", attempt(item="c", real_past_paper=True), "unknown field 'real_past_paper'")


@pytest.mark.parametrize("change,needle", [
    ({"log": None}, "log"), ({"log": "notes"}, "log"), ({"log": "2026-10-17-1000"}, "not found"),
])
def test_record_needs_this_sessions_log(home, root, change, needle):
    record_course(home)
    payload = attempt(**change)
    if change["log"] is None:
        del payload["log"]
    fails(home, "record", payload, needle)


def test_record_requires_distinct_items_and_day(home, root):
    record_course(home)
    checked(home, "a", "b")
    checked(home, "c", session="s2")
    payload = attempt(item="a")
    assert ok(home, "record", payload)["status"] == "shaky"
    assert ok(home, "record", payload)["duplicate"] is True
    assert ok(home, "record", {**payload, "item": "b"})["status"] == "shaky"
    assert ok(home, "record", {**payload, "item": "c", "date": "2026-10-18", "session": "s2"})["status"] == "mastered"


def test_record_first_miss_once_then_right_after_guidance_as_assisted(home, root):
    """Standard retries: the first wrong answer on an item records once, repeated
    misses on it record nothing, and the later right answer records as assisted."""
    record_course(home)
    checked(home, "a")
    p = attempt(item="a", outcome="wrong")
    assert ok(home, "record", p)["status"] == "gap"
    for _ in range(2):
        again = ok(home, "record", p)
        assert (again["recorded"], again["duplicate"]) == (False, True)
    right = ok(home, "record", {**p, "outcome": "assisted"})
    assert (right["recorded"], right["status"]) == (True, "shaky")
    assert ok(home, "record", {**p, "outcome": "assisted"})["duplicate"] is True
    assert ok(home, "record", p)["duplicate"] is True
    row = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"][0]
    assert (row["assisted"], row["unassisted"]) == (1, 0)
    assert row["evidence"].count(": wrong") == 1 and row["evidence"].endswith(": assisted")


def test_record_right_after_a_miss_on_the_same_item_never_counts_unassisted(home, root):
    record_course(home)
    checked(home, "a")
    checked(home, "a", session="s2")
    p = attempt(item="a", outcome="wrong")
    ok(home, "record", p)
    assert ok(home, "record", {**p, "outcome": "unassisted"})["recorded"] is True
    row = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"][0]
    assert (row["assisted"], row["unassisted"], row["status"]) == (1, 0, "shaky")
    # a miss in an earlier session does not taint a later session's solve
    assert ok(home, "record", {**p, "outcome": "unassisted", "session": "s2",
                               "date": "2026-10-18"})["recorded"] is True
    row = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"][0]
    assert (row["assisted"], row["unassisted"]) == (1, 1)


@pytest.mark.parametrize("change,status,recorded", [
    ({"item": "real"}, "mastered", True),
    ({"item": "a", "session": "s2"}, "shaky", True),  # the same item again, real this time
    ({"item": "b", "outcome": "assisted"}, "shaky", True),
    ({"item": "b", "outcome": "wrong"}, "gap", True),
    ({"item": "pending"}, "shaky", False),
    ({"item": "caught"}, "shaky", False),
])
def test_record_boundaries(home, root, change, status, recorded):
    cdir = record_course(home)
    checked(home, "a", "b")
    checked(home, "real", real=True)
    checked(home, "a", session="s2", real=True)
    checked(home, "caught", verdict="wrong")
    _ok(VF, home, "submit", {"term": TERM, "course": "CS201 Theory", "session": "s1", "questions": [
        {"item": "pending", "topic": "Heaps", "origin": "practice", "question": "q", "key": "k"}]})
    p = attempt(item="a")
    ok(home, "record", p)
    r = ok(home, "record", {**p, **change})
    assert (r["status"], r["recorded"]) == (status, recorded)


def test_record_override_legacy_and_recent(home, root):
    c = record_course(home, mastery=[("Heaps", "mastered", "2026-10-01", 2, 5)])
    original = (c / ".state/mastery.md").read_text()
    checked(home, "a", "b", real=True)
    checked(home, "b", "c", session="s2", real=True)
    p = attempt(item="a", outcome="wrong")
    assert ok(home, "record", p)["status"] == "shaky"
    ok(home, "record", {**p, "override": True})
    assert not ok(home, "record", {**p, "item": "b", "outcome": "unassisted"})["recorded"]
    assert ok(home, "record", {**p, "session": "s2", "item": "b", "outcome": "unassisted"})["status"] == "shaky"
    assert ok(home, "record", {**p, "session": "s2", "item": "c", "outcome": "unassisted"})["status"] == "mastered"
    progress = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))
    row = progress["topics"][0]
    assert row["evidence"].count("2026-10-17:") == 3
    assert row["unassisted"] == 7
    assert (c / ".state/mastery.md").read_text().startswith(original)


@pytest.mark.parametrize("change,field", [
    ({"date": "2026-02-30"}, "date"), ({"outcome": "correct"}, "outcome"),
    ({"item": ""}, "item"), ({"session": "\n"}, "session"),
    ({"override": 1}, "override"),
    ({"gate": {"decision": "show", "counts_for_mastery": True}}, "unknown field 'gate'"),
    ({"explanation_only": True}, "unknown field 'explanation_only'"),
])
def test_record_invalid(home, root, change, field):
    record_course(home)
    fails(home, "record", {**attempt(item="a"), **change}, field)


def test_record_rejects_an_unknown_outcome_and_names_all_four(home, root):
    record_course(home)
    fails(home, "record", attempt(item="a", outcome="half"),
          "outcome must be unassisted, assisted, partial or wrong")


@pytest.mark.parametrize("before,after", [
    (None, "shaky"), ("shaky", "shaky"), ("gap", "gap"), ("mastered", "shaky"),
])
def test_record_a_partial_answer_moves_the_topic(home, root, before, after):
    """A partly right answer: an unseen topic becomes shaky, a gap stays a gap, mastered drops to shaky."""
    record_course(home, mastery=[("Heaps", before, "2026-10-01", 0, 1)] if before else ())
    checked(home, "a")
    out = ok(home, "record", attempt(item="a", outcome="partial"))
    assert (out["recorded"], out["status"]) == (True, after)
    row = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"][0]
    assert (row["status"], row["assisted"], row["unassisted"]) == (after, 0, 0 if before is None else 1)


def test_record_a_partial_answer_clears_solves_so_mastered_needs_two_fresh_ones(home, root):
    record_course(home)
    for n, session in enumerate(("s1", "s2", "s3", "s4"), start=1):
        checked(home, f"q{n}", session=session)
    day = {"s1": "2026-10-17", "s2": "2026-10-18", "s3": "2026-10-19", "s4": "2026-10-20"}
    def rec(n: int, session: str, outcome: str) -> str:
        return ok(home, "record", attempt(item=f"q{n}", session=session, date=day[session],
                                          outcome=outcome))["status"]
    assert rec(1, "s1", "unassisted") == "shaky"
    assert rec(2, "s2", "partial") == "shaky"
    assert rec(3, "s3", "unassisted") == "shaky"  # the solve before the partial answer no longer counts
    assert rec(4, "s4", "unassisted") == "mastered"


@pytest.mark.parametrize("retry", ["partial", "wrong"])
def test_record_a_miss_after_a_partial_answer_is_a_duplicate(home, root, retry):
    record_course(home)
    checked(home, "a")
    ok(home, "record", attempt(item="a", outcome="partial"))
    again = ok(home, "record", attempt(item="a", outcome=retry))
    assert (again["recorded"], again["duplicate"]) == (False, True)


def test_record_a_right_answer_after_a_partial_one_as_assisted(home, root):
    cdir = record_course(home)
    checked(home, "a")
    ok(home, "record", attempt(item="a", outcome="partial"))
    right = ok(home, "record", attempt(item="a", outcome="unassisted"))
    assert (right["recorded"], right["status"]) == (True, "shaky")
    row = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"][0]
    assert (row["assisted"], row["unassisted"]) == (1, 0)
    assert results(cdir)[-1] == f"- a {PRACTICE} (Heaps): assisted solve"


def test_record_writes_partial_in_the_results_line_and_the_evidence(home, root):
    cdir = record_course(home)
    checked(home, "a")
    ok(home, "record", attempt(item="a", outcome="partial"))
    assert results(cdir) == [f"- a {PRACTICE} (Heaps): partial"]
    row = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))["topics"][0]
    assert row["evidence"] == f"2026-10-17: a {PRACTICE}: partial"


def test_record_a_partial_knowledge_gauge_answer(home, root):
    cdir = record_course(home)
    checked(home, "gauge:Heaps:1")
    out = ok(home, "record", attempt(item="gauge:Heaps:1", outcome="partial"))
    assert (out["recorded"], out["status"]) == (True, "shaky")
    assert results(cdir) == [f"- gauge:Heaps:1 {PRACTICE} (Heaps): partial"]


def test_record_initialization_and_legacy_evidence(home, root):
    record_course(home, mastery=[("Heaps", "shaky", "2026-10-01", 0, 1)])
    init = dict(term=TERM, course="CS201 Theory", topic="Graphs", initialize=True)
    assert ok(home, "record", init)["status"] == "unseen"
    assert ok(home, "record", init)["duplicate"]
    p = attempt(item="explain:heaps", outcome="assisted", override=True)
    assert ok(home, "record", p)["recorded"]  # an override needs no ledger entry
    result = ok(home, "progress", dict(now=NOW, term=TERM, course="CS201 Theory"))
    assert "2026-10-01: ev" in result["topics"][0]["evidence"]
    assert ok(home, "record", {**p, "session": "s2"})["recorded"]


def test_start_class_ignores_route_size_and_topic_times(home, root):
    # A long, slow route four days out used to switch to Urgent; only exam proximity decides now.
    c = course(home, mastery=[(f"T{i}", "gap", "", 0, 0) for i in range(30)])
    profile(root, exams=[("CS201", "final", "2026-10-21")])
    (c / ".state/logs/timing.md").write_text(
        "## Topic timings\n| topic | started | ended |\n|---|---|---|\n"
        + "".join(f"| T{i} | 2026-10-16T0{i}:00:00+03:00 | 2026-10-16T0{i}:50:00+03:00 |\n" for i in range(3)))
    out = ok(home, "start", {"now": NOW, "term": TERM, "course": c.name})
    assert (out["class"]["class"], out["class"]["reason"]) == ("Standard", "calm")
    assert "delay_line" not in out


# --- teaching settings (preference state) ------------------------------------------

DEFAULT_AXES = {"support": {"level": "method-first", "provenance": "default", "wording": None},
                "frequency": {"level": "key decisions", "provenance": "default", "wording": None},
                "depth": {"level": "why", "provenance": "default", "wording": None}}


def test_prefs_defaults_without_state(home, root):
    profile(root)
    before = snapshot(home)
    out = ok(home, "prefs", {})
    assert out["axes"] == DEFAULT_AXES and out["saved"] is False
    assert out["line"] == ("Teaching settings: support method-first (default), guiding-question frequency "
                           "key decisions (default), guiding-question depth why (default).")
    assert snapshot(home) == before


def test_prefs_needs_a_workspace(home):
    fails(home, "prefs", {}, "no workspace")


def _legacy_profile(root: Path, dial: str) -> None:
    profile(root)
    text = (root / ".state" / "profile.md").read_text(encoding="utf-8")
    text = text.replace("level:\n", f"level:\ndial_preference: {dial}\n")
    text += "\n## Rung hints\n| topic type | rung that worked |\n|---|---|\n| Recursion | analogy |\n"
    (root / ".state" / "profile.md").write_text(text, encoding="utf-8")


LEGACY_AXES = {**DEFAULT_AXES, "frequency": {"level": "checks only", "provenance": "legacy", "wording": None}}


@pytest.mark.parametrize("dial", ["", "none", "<none, or the preference saved after a frustration override>"])
def test_prefs_unset_dial_preference_is_default(home, root, dial):
    _legacy_profile(root, dial)
    assert ok(home, "prefs", {})["axes"] == DEFAULT_AXES


def test_legacy_dial_preference_reads_as_checks_only(home, root):
    _legacy_profile(root, "fewer questions (2026-10-01)")
    before = snapshot(home)
    out = ok(home, "prefs", {})
    assert out["axes"] == LEGACY_AXES and out["saved"] is False  # rung hints ignored: support stays default
    assert snapshot(home) == before


def test_legacy_import_saves_once_and_leaves_memory_untouched(home, root):
    cdir = course(home, mastery=TWO_LEFT, save={"next_topic": "Sorting"})
    (cdir / ".state" / "logs" / "2026-10-01-0900.md").write_text("started: 2026-10-01T09:00:00+03:00\n",
                                                                  encoding="utf-8")
    _legacy_profile(root, "fewer questions (2026-10-01)")
    memory = {p: p.read_bytes() for p in [root / ".state" / "profile.md", cdir / ".state" / "mastery.md",
                                          cdir / ".state" / "save.md", cdir / ".state" / "logs" / "2026-10-01-0900.md"]}
    out = ok(home, "pref-event", {"event": "legacy-import"})
    assert out["axes"] == LEGACY_AXES and out["saved"] is True and out["changed"] is True
    assert out["line"] == "Your earlier \"fewer questions\" choice is now guiding-question frequency checks only."
    state = root / ".state" / "preferences.json"
    saved = state.read_bytes()
    assert json.loads(saved) == {"version": 1, "axes": LEGACY_AXES}
    assert {p: p.read_bytes() for p in memory} == memory  # dial_preference and rung hints stay in place
    again = ok(home, "pref-event", {"event": "legacy-import"})
    assert again["changed"] is False and again["axes"] == LEGACY_AXES
    assert again["line"] == "Teaching settings already saved."
    assert state.read_bytes() == saved
    assert ok(home, "prefs", {})["saved"] is True
    assert list((root / ".state").glob(".preferences.json.*")) == []  # no temp file left behind


def test_legacy_import_without_dial_preference_saves_defaults(home, root):
    _legacy_profile(root, "none")
    out = ok(home, "pref-event", {"event": "legacy-import"})
    assert out["axes"] == DEFAULT_AXES and out["changed"] is True
    assert out["line"] == "Teaching settings saved with the defaults."


@pytest.mark.parametrize("axis,level,wording", [
    ("support", "example-first", "for math, always show an example first"),
    ("frequency", "checks only", "ask fewer questions"),
    ("depth", "what-if", "from now on ask me what-if questions"),
])
def test_explicit_request_changes_only_its_axis(home, root, axis, level, wording):
    _legacy_profile(root, "fewer questions (2026-10-01)")
    out = ok(home, "pref-event", {"event": "explicit", "axis": axis, "level": level, "wording": wording})
    expected = {**LEGACY_AXES, axis: {"level": level, "provenance": "explicit", "wording": wording}}
    assert out["axes"] == expected and out["changed"] is True
    names = {"support": "support", "frequency": "guiding-question frequency", "depth": "guiding-question depth"}
    assert out["line"] == f"Saved for every course: {names[axis]} is now {level}."
    assert ok(home, "prefs", {})["axes"] == expected
    saved = (root / ".state" / "preferences.json").read_bytes()
    again = ok(home, "pref-event", {"event": "explicit", "axis": axis, "level": level, "wording": wording})
    assert again["changed"] is False and again["axes"] == expected
    assert (root / ".state" / "preferences.json").read_bytes() == saved  # byte-identical rerun


def test_explicit_request_moves_any_distance_and_keeps_latest_wording(home, root):
    profile(root)
    ok(home, "pref-event", {"event": "explicit", "axis": "support", "level": "try-first",
                            "wording": "let me try first"})
    out = ok(home, "pref-event", {"event": "explicit", "axis": "support", "level": "example-first",
                                  "wording": "  always   explain with an example first "})
    assert out["axes"]["support"] == {"level": "example-first", "provenance": "explicit",
                                      "wording": "always explain with an example first"}
    assert out["axes"]["frequency"] == DEFAULT_AXES["frequency"]


@pytest.mark.parametrize("payload,needle", [
    ({"event": "explicit", "axis": "support", "level": "checks only", "wording": "x"}, "level for support"),
    ({"event": "explicit", "axis": "pace", "level": "why", "wording": "x"}, "axis must be"),
    ({"event": "explicit", "axis": "depth", "level": "why"}, "wording"),
    ({"event": "explicit", "axis": "depth", "level": "why", "wording": "  "}, "wording"),
    ({"event": "explicit", "axis": "depth", "level": "why", "wording": "a\nb"}, "wording"),
    ({"event": "explicit", "axis": "depth", "level": "why", "wording": "w" * 201}, "wording"),
    ({"event": "explicit", "axis": "depth", "level": "why", "wording": "x", "course": "CS201"}, "course"),
    ({"event": "legacy-import", "axis": "depth"}, "axis"),
    ({"event": "sampler", "axis": "depth", "level": "try-first"}, "level for depth"),
    ({"event": "sampler", "axis": "pace", "level": "why"}, "axis must be"),
    ({"event": "sampler", "axis": "depth", "level": "why", "wording": "x"}, "wording"),
    ({"event": "sampler-skip", "axis": "depth"}, "axis"),
    ({"event": "frustrated"}, "event must be"),
    ({}, "event must be"),
])
def test_pref_event_rejects_invalid_input_and_writes_nothing(home, root, payload, needle):
    _legacy_profile(root, "fewer questions (2026-10-01)")
    before = snapshot(home)
    fails(home, "pref-event", payload, needle)
    assert snapshot(home) == before


def test_prefs_reads_nothing_extra(home, root):
    profile(root)
    fails(home, "prefs", {"axis": "support"}, "axis")


@pytest.mark.parametrize("content", ["not json", '{"version": 1}', '{"version": 2, "axes": {}}',
                                     json.dumps({"version": 1, "axes": DEFAULT_AXES, "sampler_skipped": False}),
                                     json.dumps({"version": 1, "axes": DEFAULT_AXES, "whats_new_seen": "yes"}),
                                     json.dumps({"version": 1, "axes": {**{a: dict(v) for a, v in
                                                 DEFAULT_AXES.items()}, "depth": {"level": "deep",
                                                 "provenance": "default", "wording": None}}}),
                                     json.dumps({"version": 1, "axes": {**DEFAULT_AXES, "support": {
                                         "level": "try-first", "provenance": "explicit", "wording": None}}})])
def test_damaged_preference_state_is_refused(home, root, content):
    profile(root)
    state = root / ".state" / "preferences.json"
    state.write_text(content, encoding="utf-8")
    before = snapshot(home)
    fails(home, "prefs", {}, "preferences.json is damaged")
    fails(home, "pref-event", {"event": "explicit", "axis": "depth", "level": "why", "wording": "x"}, "damaged")
    assert snapshot(home) == before


def test_symlinked_preference_state_is_refused(home, root, tmp_path):
    profile(root)
    target = tmp_path / "elsewhere.json"
    target.write_text(json.dumps({"version": 1, "axes": DEFAULT_AXES}), encoding="utf-8")
    (root / ".state" / "preferences.json").symlink_to(target)
    fails(home, "prefs", {}, "symlink")
    fails(home, "pref-event", {"event": "legacy-import"}, "symlink")


# --- knowledge gauge (issue #39) -----------------------------------------------------

GAUGE_LOG = "2026-10-17-0900"


def gauge_args(cdir: Path, now: str = NOW, log_name: str = GAUGE_LOG) -> dict:
    return {"now": now, "term": TERM, "course": cdir.name, "log": log_name}


def test_start_gauge_covers_only_unseen_topics_until_done(home, root):
    """The Standard gauge is due once per course and skips topics with any evidence."""
    course(home, mastery=TWO_LEFT + [("Trees", "shaky", "2026-10-11", 1, 0)])
    out = ok(home, "start", {"now": NOW})
    assert out["gauge"] == {"done": False, "topics": ["Sorting"]}


def test_start_gauge_is_null_for_a_course_without_topics(home, root):
    """No topics: no gauge, never from the course name, and the marker stays unset."""
    cdir = course(home)
    assert ok(home, "start", {"now": NOW})["gauge"] is None
    index(cdir, SLIDES)  # files indexed, still no topics
    assert ok(home, "start", {"now": NOW})["gauge"] is None
    index(cdir, SLIDES, SLIDE_TOPICS[:2])  # topics arrive: the gauge is due at this session
    assert ok(home, "start", {"now": NOW})["gauge"] == {"done": False, "topics": ["Heaps", "Graphs"]}


def test_gauge_sets_the_marker_once_per_course(home, root):
    cdir = course(home, mastery=TWO_LEFT)
    log(cdir, GAUGE_LOG, session_log(NOW))
    path = cdir / ".state/logs" / f"{GAUGE_LOG}.md"
    out = ok(home, "gauge", gauge_args(cdir))
    assert (out["gauge_done"], out["already_done"]) == (NOW, False)
    assert out["log"] == str(path)
    assert out["line"] == "Knowledge gauge done for CS201 Theory: it will not run again."
    assert path.read_text(encoding="utf-8") == session_log(NOW) + f"gauge_done: {NOW}\n"
    assert ok(home, "start", {"now": NOW})["gauge"] == {"done": True, "topics": []}
    # A later session, even in another log, finds the marker and writes nothing.
    later = "2026-10-20T09:00:00+03:00"
    log(cdir, "2026-10-20-0900", session_log(later))
    before = snapshot(home)
    again = ok(home, "gauge", gauge_args(cdir, later, "2026-10-20-0900"))
    assert snapshot(home) == before
    assert (again["gauge_done"], again["already_done"]) == (NOW, True)
    assert again["line"] == "Knowledge gauge already done for CS201 Theory."


def test_existing_course_without_marker_gets_the_gauge_once(home, root):
    """Courses from before the gauge (first_contact already logged) are still due once."""
    cdir = course(home, mastery=TWO_LEFT)
    log(cdir, "2026-10-01-0900", session_log("2026-10-01T09:00:00+03:00", "2026-10-01T10:00:00+03:00",
                                             "first_contact: 2026-10-01T09:00:00+03:00\ngauge_done: soon\n"))
    assert ok(home, "start", {"now": NOW})["gauge"] == {"done": False, "topics": ["Sorting"]}


def test_gauge_refusals_write_nothing(home, root):
    cdir = course(home)  # no topics yet: no gauge, the marker stays unset
    log(cdir, GAUGE_LOG, session_log(NOW))
    before = snapshot(home)
    fails(home, "gauge", gauge_args(cdir), "no topics yet")
    assert snapshot(home) == before
    assert ok(home, "start", {"now": NOW})["gauge"] is None
    index(cdir, SLIDES, SLIDE_TOPICS[:1])
    before = snapshot(home)
    fails(home, "gauge", gauge_args(cdir, log_name="2026-10-17-0901"), "not found")
    fails(home, "gauge", gauge_args(cdir, log_name="../../profile"), "log must be")
    fails(home, "gauge", {**gauge_args(cdir), "course": "NOPE1 X"}, "course")
    fails(home, "gauge", {**gauge_args(cdir), "x": 1}, "unknown field 'x'")
    fails(home, "gauge", {k: v for k, v in gauge_args(cdir).items() if k != "now"}, "now is required")
    assert snapshot(home) == before


def test_gauge_answers_record_unassisted_and_leave_teaching_settings_alone(home, root):
    """One right gauge answer never marks a topic mastered, and the gauge is no preference evidence."""
    cdir = course(home, mastery=TWO_LEFT)
    log(cdir, GAUGE_LOG, session_log(NOW))
    checked(home, "gauge:sorting:1", session=GAUGE_LOG, topic="Sorting")
    answer = dict(term=TERM, course="CS201 Theory", topic="Sorting", item="gauge:sorting:1", log=GAUGE_LOG,
                  outcome="unassisted", session=GAUGE_LOG, date="2026-10-17")
    assert ok(home, "record", answer)["status"] == "shaky"
    ok(home, "gauge", gauge_args(cdir))
    assert not (root / ".state" / session.PREFS_FILE).exists()
    assert ok(home, "prefs", {})["saved"] is False
    sorting = next(t for t in ok(home, "progress", {"now": NOW})["topics"] if t["name"] == "Sorting")
    assert (sorting["status"], sorting["unassisted"], sorting["assisted"]) == ("shaky", 1, 0)


# --- start: the student's delivery choice (issue #36) ------------------------------

def test_default_class_is_decided_by_the_exam_date(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-10-19T00:00:00+03:00")])
    out = ok(home, "start", {"now": "2026-10-17T18:00:00+03:00"})
    assert (out["class"]["class"], out["class"]["decided_by"]) == ("Urgent", "exam date")
    assert out["line"] == "Urgent delivery: exam in 30 hours"


@pytest.mark.parametrize("cell,choice,line", [
    ("2026-10-19T00:00:00+03:00", "Standard", "Standard delivery: you asked; exam in 30 hours"),
    ("2026-11-05", "Urgent", "Urgent delivery: you asked; exam in 19 days"),
])
def test_session_choice_overrides_the_exam_date_both_ways(home, root, cell, choice, line):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", cell)])
    before = snapshot(root)
    out = ok(home, "start", {"now": "2026-10-17T18:00:00+03:00", "choice": choice})
    assert (out["class"]["class"], out["class"]["decided_by"]) == (choice, "session choice")
    assert out["line"] == out["class"]["line"] == line
    assert snapshot(root) == before  # a session choice is not saved
    later = ok(home, "start", {"now": "2026-10-17T18:00:00+03:00"})  # reassessed next session
    assert later["class"]["decided_by"] == "exam date" and later["class"]["class"] != choice


def test_lasting_choice_is_saved_for_the_exam_and_used_next_session(home, root):
    cdir = course(home, mastery=TWO_LEFT, save={"next_topic": "Sorting"})
    profile(root, exams=[("CS201", "final", "2026-10-19T00:00:00+03:00")])
    now = "2026-10-17T18:00:00+03:00"
    out = ok(home, "start", {"now": now, "choice": "Standard", "lasting": True})
    assert (out["class"]["class"], out["class"]["decided_by"]) == ("Standard", "lasting choice")
    assert out["line"] == "Standard delivery: you asked, until your final; exam in 30 hours"
    save = (cdir / ".state" / "save.md").read_text(encoding="utf-8")
    assert "delivery_choice: Standard 2026-10-19 final\n" in save and "next_topic: Sorting\n" in save
    later = ok(home, "start", {"now": "2026-10-18T09:00:00+03:00"})
    assert (later["class"]["class"], later["class"]["decided_by"]) == ("Standard", "lasting choice")
    assert later["line"] == "Standard delivery: you asked, until your final; exam in 15 hours"
    again = ok(home, "start", {"now": now, "choice": "Standard", "lasting": True})  # a rerun changes nothing
    assert (cdir / ".state" / "save.md").read_text(encoding="utf-8") == save and again["line"] == out["line"]


def test_session_choice_beats_a_lasting_choice_for_one_session(home, root):
    course(home, mastery=TWO_LEFT, save={"delivery_choice": "Standard 2026-10-19 final"})
    profile(root, exams=[("CS201", "final", "2026-10-19T00:00:00+03:00")])
    out = ok(home, "start", {"now": "2026-10-17T18:00:00+03:00", "choice": "Urgent"})
    assert (out["class"]["class"], out["class"]["decided_by"]) == ("Urgent", "session choice")


@pytest.mark.parametrize("now", [
    "2026-10-19T00:30:00+03:00",  # the timed midterm has just passed
    "2026-10-19T12:00:00+03:00",
])
def test_lasting_choice_expires_when_its_exam_passes(home, root, now):
    course(home, mastery=TWO_LEFT, save={"delivery_choice": "Standard 2026-10-19 midterm"})
    profile(root, exams=[("CS201", "midterm", "2026-10-19T00:00:00+03:00"),
                         ("CS201", "final", "2026-10-20T09:00:00+03:00")])
    out = ok(home, "start", {"now": now})
    assert out["exam_name"] == "final"
    assert (out["class"]["class"], out["class"]["decided_by"]) == ("Urgent", "exam date")


def test_lasting_choice_on_a_date_only_exam_holds_through_its_day(home, root):
    course(home, mastery=TWO_LEFT, save={"delivery_choice": "standard 2026-10-17 final"})
    profile(root, exams=[("CS201", "Final", "2026-10-17")])
    out = ok(home, "start", {"now": NOW})
    assert (out["class"]["class"], out["class"]["decided_by"]) == ("Standard", "lasting choice")
    assert out["line"] == "Standard delivery: you asked, until your Final; exam today, time unknown"
    gone = ok(home, "start", {"now": "2026-10-18T09:00:00+03:00"})
    assert gone["class"]["decided_by"] == "exam date"


@pytest.mark.parametrize("cell", ["Urgent 2026-10-19 midterm", "Urgent 2026-11-05", "maybe", "<none>"])
def test_a_lasting_choice_for_another_exam_or_unreadable_is_ignored(home, root, cell):
    course(home, mastery=TWO_LEFT, save={"delivery_choice": cell})
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    out = ok(home, "start", {"now": NOW})
    assert (out["class"]["class"], out["class"]["decided_by"]) == ("Standard", "exam date")


def test_a_new_lasting_choice_replaces_the_saved_one(home, root):
    cdir = course(home, mastery=TWO_LEFT, save={"delivery_choice": "Standard 2026-10-01 quiz", "status": "on-track"})
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    ok(home, "start", {"now": NOW, "choice": "Urgent", "lasting": True})
    save = (cdir / ".state" / "save.md").read_text(encoding="utf-8")
    assert save == "# Save\n\ndelivery_choice: Urgent 2026-11-05 final\nstatus: on-track\n"


@pytest.mark.parametrize("payload,needle", [
    ({"choice": "Normal"}, "choice must be Standard or Urgent"),
    ({"choice": "standard"}, "choice must be Standard or Urgent"),
    ({"lasting": True}, "true needs a choice"),
    ({"choice": "Urgent", "lasting": "yes"}, "lasting must be true or false"),
])
def test_bad_choice_input_exits_2(home, root, payload, needle):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-11-05")])
    fails(home, "start", {"now": NOW, **payload}, needle)


def test_lasting_choice_needs_an_upcoming_exam(home, root):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "unknown")])
    before = snapshot(root)
    fails(home, "start", {"now": NOW, "choice": "Urgent", "lasting": True}, "lasting needs an upcoming exam")
    assert snapshot(root) == before


def test_debrief_rejects_a_choice(home, root):
    course(home, mastery=TWO_LEFT)
    fails(home, "debrief", {"now": NOW, "choice": "Urgent"}, "choice")


def test_a_chosen_urgent_session_defers_a_due_debrief(home, root):
    course(home, mastery=TWO_LEFT, save={"pending_debrief": "2026-10-10 midterm"})
    profile(root, exams=[("CS201", "midterm", "2026-10-10"), ("CS201", "final", "2026-11-05")])
    assert ok(home, "start", {"now": NOW})["debrief"]["due"] is True
    out = ok(home, "start", {"now": NOW, "choice": "Urgent"})
    assert (out["debrief"]["due"], out["debrief"]["deferred"]) == (False, True)


# --- Exam scope (#45) -----------------------------------------------------------------

MIDTERM = ("CS201", "midterm", "2026-11-05")
FINAL = ("CS201", "final", "2026-12-20 10:00")
WORDS = "the midterm covers sessions 1-19"


def save_scope(home, *, exam_name="midterm", exam_date="2026-11-05", words=WORDS, now=NOW, **lists) -> dict:
    return ok(home, "scope", {"now": now, "term": TERM, "course": "CS201 Theory", "exam_name": exam_name,
                              "exam_date": exam_date, "words": words, **lists})


def test_scope_is_saved_with_the_exam_and_start_reports_it_in_later_sessions(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM, FINAL])
    out = save_scope(home, **{"in": ["Graphs", "Heaps"], "out": ["Sorting"]})
    assert out["line"] == "Scope of your midterm on 2026-11-05 saved: 2 in, 1 out."
    assert out["changed"] is True
    assert out["scope"] == {"words": WORDS, "in": ["Graphs", "Heaps"], "out": ["Sorting"], "unsure": []}
    for now in (NOW, "2026-10-25T18:00:00+03:00"):  # survives across sessions, used unchanged
        start = ok(home, "start", {"now": now})
        assert start["exam_name"] == "midterm"
        assert start["scope"] == {"words": WORDS, "in": ["Graphs", "Heaps"], "out": ["Sorting"], "unsure": [],
                                  "new": []}


ROUTE4 = [("Sorting", "gap", "2026-10-10", 1, 0), ("Heaps", "unseen", "", 0, 0),
          ("Graphs", "shaky", "2026-10-10", 1, 0), ("Tries", "unseen", "", 0, 0)]


def test_standard_route_puts_out_of_scope_topics_last_marked_and_removes_none(home, root):
    # save.md points at an out-of-scope topic: the first in-scope topic is picked instead.
    course(home, mastery=ROUTE4, save={"next_topic": "Sorting"})
    profile(root, exams=[MIDTERM, FINAL])
    save_scope(home, **{"in": ["Heaps", "Graphs"], "out": ["sorting"]})
    out = ok(home, "start", {"now": NOW})
    assert out["class"]["class"] == "Standard"
    assert out["remaining"] == [{"name": "Heaps", "status": "unseen", "scope": "in"},
                                {"name": "Graphs", "status": "shaky", "scope": "in"},
                                {"name": "Tries", "status": "unseen", "scope": "not checked"},
                                {"name": "Sorting", "status": "gap", "scope": "out"}]
    assert out["topic"]["name"] == "Heaps"
    assert out["scope"]["new"] == ["Tries"]


def test_gauge_skips_unseen_topics_that_are_not_on_the_exam(home, root):
    course(home, mastery=ROUTE4)
    profile(root, exams=[MIDTERM, FINAL])
    assert ok(home, "start", {"now": NOW})["gauge"] == {"done": False, "topics": ["Heaps", "Tries"]}
    save_scope(home, **{"in": ["Heaps", "Graphs"], "out": ["Tries"]})
    assert ok(home, "start", {"now": NOW})["gauge"] == {"done": False, "topics": ["Heaps"]}


def test_remaining_line_lists_whats_left_with_the_next_exams_scope_marks(home, root):
    course(home, mastery=ROUTE4)
    profile(root, exams=[MIDTERM, FINAL])
    assert ok(home, "start", {"now": NOW})["remaining_line"] == (
        "Left on your route:\n- Sorting (gap)\n- Heaps (unseen)\n- Graphs (shaky)\n- Tries (unseen)")
    save_scope(home, **{"in": ["Heaps", "Graphs"], "out": ["sorting"]})
    assert ok(home, "start", {"now": NOW})["remaining_line"] == (
        "Left on your route:\n- Heaps (unseen)\n- Graphs (shaky)\n- Tries (unseen, not checked)\n"
        "- Sorting (gap, not on your next exam)")


def test_remaining_line_is_null_when_nothing_is_left(home, root):
    course(home, mastery=[("Heaps", "mastered", "2026-10-10", 0, 2)])
    profile(root)
    out = ok(home, "start", {"now": NOW})
    assert out["remaining"] == [] and out["remaining_line"] is None


def test_standard_route_offers_out_of_scope_topics_once_nothing_else_is_left(home, root):
    course(home, mastery=[("Heaps", "mastered", "2026-10-16", 0, 2), ("Sorting", "gap", "2026-10-10", 1, 0)],
           save={"next_topic": "Sorting"})
    profile(root, exams=[MIDTERM])
    save_scope(home, **{"in": ["Heaps"], "out": ["Sorting"]})
    out = ok(home, "start", {"now": NOW})
    assert out["remaining"] == [{"name": "Sorting", "status": "gap", "scope": "out"}]
    assert out["topic"]["name"] == "Sorting"


def test_without_a_scope_the_route_is_unchanged(home, root):
    course(home, mastery=ROUTE4, save={"next_topic": "Sorting"})
    profile(root, exams=[MIDTERM])
    out = ok(home, "start", {"now": NOW})
    assert [(r["name"], r["scope"]) for r in out["remaining"]] == [
        ("Sorting", None), ("Heaps", None), ("Graphs", None), ("Tries", None)]
    assert out["topic"]["name"] == "Sorting" and out["scope"] is None


def test_scope_expires_with_its_exam_and_the_next_exams_scope_applies(home, root):
    course(home, mastery=ROUTE4)
    profile(root, exams=[MIDTERM, FINAL])
    save_scope(home, **{"in": ["Heaps"], "out": ["Sorting", "Graphs"]})
    after = "2026-11-06T09:00:00+02:00"  # the midterm (2026-11-05) has passed: start picks the final
    out = ok(home, "start", {"now": after})
    assert out["exam_name"] == "final" and out["scope"] is None
    assert [r["scope"] for r in out["remaining"]] == [None] * 4
    save_scope(home, exam_name="final", exam_date="2026-12-20", words="everything", now=after,
               **{"in": ["Sorting", "Heaps", "Graphs", "Tries"]})
    out = ok(home, "start", {"now": after})
    assert out["scope"]["words"] == "everything" and out["scope"]["out"] == []
    # The midterm's scope is still in scope.md, kept for its own exam.
    assert ok(home, "start", {"now": NOW})["scope"]["words"] == WORDS


FINGERPRINT = """# Fingerprint

## Question types
| type | frequency | marks |
|---|---|---|
| DFA construction (source: past-papers/mt1.pdf) | 2 of 2 papers | 15 |
| PDA construction (source: past-papers/f1.pdf) (tentative) | 1 of 2 papers | 15 |
| Heaps (source: past-papers/mt1.pdf) | 2 of 2 papers | 10 |
"""


def test_new_question_types_and_topics_found_after_confirmation_are_listed_once_as_new(home, root):
    cdir = course(home, mastery=TWO_LEFT)
    (cdir / ".state" / "fingerprint.md").write_text(FINGERPRINT, encoding="utf-8")
    profile(root, exams=[MIDTERM])
    save_scope(home, **{"in": ["Heaps", "DFA construction"], "out": ["Sorting"]})
    assert ok(home, "start", {"now": NOW})["scope"]["new"] == ["Graphs", "PDA construction"]
    # The student answers: Graphs is on it, PDA unsure. Nothing is new any more.
    save_scope(home, **{"in": ["Heaps", "DFA construction", "Graphs"], "out": ["Sorting"],
                        "unsure": ["PDA construction"]})
    scope = ok(home, "start", {"now": NOW})["scope"]
    assert scope["new"] == [] and scope["unsure"] == ["PDA construction"]


@pytest.mark.parametrize("cell, now, ask", [
    ("2026-11-05", "2026-11-03T09:00:00+02:00", True),           # two days ahead
    ("2026-11-05 12:30", "2026-11-05T08:00:00+02:00", True),     # a timed exam today
    ("2026-11-05", "2026-11-02T09:00:00+02:00", False),          # three days ahead: not yet
])
def test_start_asks_for_the_scope_once_more_within_two_days(home, root, cell, now, ask):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "midterm", cell)])
    assert ok(home, "start", {"now": now})["ask_exam_scope"] is ask


def test_a_saved_scope_or_dont_know_stops_the_two_day_scope_question(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM])
    near = "2026-11-04T09:00:00+02:00"
    assert ok(home, "start", {"now": near})["ask_exam_scope"] is True
    out = save_scope(home, words="don't know", now=near)  # no lists: scope unknown, asked
    assert out["line"] == "Scope of your midterm on 2026-11-05: unknown, saved so it is not asked again."
    after = ok(home, "start", {"now": near})
    assert after["ask_exam_scope"] is False and after["scope"] is None  # unknown scope: nothing marked
    assert [r["scope"] for r in after["remaining"]] == [None, None]


def test_no_exam_never_asks_for_a_scope(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root)
    out = ok(home, "start", {"now": NOW})
    assert out["ask_exam_scope"] is False and out["scope"] is None


def test_saving_the_same_scope_again_changes_nothing_and_another_exam_keeps_its_own(home, root):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM, FINAL])
    save_scope(home, **{"in": ["Heaps"], "out": ["Sorting"]})
    save_scope(home, exam_name="Final", exam_date="2026-12-20", words="all of it", **{"in": ["Heaps", "Sorting"]})
    path = cdir / ".state" / "scope.md"
    before = snapshot(cdir / ".state")
    again = save_scope(home, **{"in": [" Heaps "], "out": ["Sorting", "sorting"]})  # same lists, normalised
    assert again["changed"] is False and snapshot(cdir / ".state") == before
    assert again["scope"] == {"words": WORDS, "in": ["Heaps"], "out": ["Sorting"], "unsure": []}
    edited = save_scope(home, **{"in": ["Heaps", "Graphs"], "out": ["Sorting"]})  # the student edits the list
    assert edited["changed"] is True
    text = path.read_text(encoding="utf-8")
    assert text.count("## ") == 2 and "- in: Graphs" in text and "words: all of it" in text


def test_a_saved_scope_follows_its_exam_when_the_date_or_time_changes(home, root):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM, FINAL])
    save_scope(home, **{"in": ["Heaps"], "out": ["Sorting"]})
    profile(root, exams=[("CS201", "midterm", "2026-11-07 14:00"), FINAL])  # the midterm moved, same name
    out = ok(home, "start", {"now": NOW})
    assert (out["exam_date"], out["exam_name"]) == ("2026-11-07", "midterm")
    assert out["scope"]["words"] == WORDS and out["scope"]["out"] == ["Sorting"]
    near = ok(home, "start", {"now": "2026-11-06T09:00:00+02:00"})
    assert near["ask_exam_scope"] is False  # it was answered for this exam: not asked again
    # Saving it again under the new date moves the section instead of adding a second one.
    save_scope(home, exam_date="2026-11-07", **{"in": ["Heaps", "Graphs"], "out": ["Sorting"]})
    text = (cdir / ".state" / "scope.md").read_text(encoding="utf-8")
    assert text.count("## ") == 1 and "## 2026-11-07 midterm" in text


def test_a_passed_exams_scope_does_not_carry_over_to_a_later_exam_of_the_same_name(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM])
    save_scope(home, **{"in": ["Heaps"], "out": ["Sorting"]})
    profile(root, exams=[MIDTERM, ("CS201", "midterm", "2026-12-01")])  # a second midterm; the first stays
    out = ok(home, "start", {"now": "2026-11-10T09:00:00+02:00"})
    assert out["exam_date"] == "2026-12-01" and out["scope"] is None


SETUP_SCOPE = {"now": NOW, "code": "CS201", "exam_name": "midterm", "exam_date": "2026-11-05", "words": WORDS}


def test_a_scope_given_at_setup_is_noted_by_course_code_and_confirmed_at_the_first_session(home, root):
    profile(root, exams=[MIDTERM])  # setup: the exam row is written, no course folder exists yet
    noted = ok(home, "scope", SETUP_SCOPE)
    assert noted["line"] == ("Scope of your midterm on 2026-11-05 noted: you confirm it at your first "
                             "study session, once the course files are in.")
    assert noted["course_dir"] is None and noted["changed"] is True
    assert noted["scope"] == {"words": WORDS, "in": [], "out": [], "unsure": []}
    assert ok(home, "scope", SETUP_SCOPE)["changed"] is False
    course(home, mastery=TWO_LEFT)  # ingest made the course
    near = "2026-11-04T09:00:00+02:00"
    for now in (NOW, near):
        out = ok(home, "start", {"now": now})
        assert out["scope_words"] == WORDS and out["scope"] is None
        assert out["ask_exam_scope"] is False  # the words are confirmed, not asked again
    save_scope(home, **{"in": ["Heaps"], "out": ["Sorting"]})  # the confirm step at the first session
    out = ok(home, "start", {"now": near})
    assert out["scope_words"] is None and out["scope"]["out"] == ["Sorting"]


def test_scope_words_are_only_for_the_matching_course_and_exam(home, root):
    profile(root, exams=[MIDTERM, FINAL, ("MA101", "midterm", "2026-11-05")])
    ok(home, "scope", {**SETUP_SCOPE, "code": "MA101"})
    course(home, mastery=TWO_LEFT)
    assert ok(home, "start", {"now": NOW})["scope_words"] is None


@pytest.mark.parametrize("change, needle", [
    ({"in": ["Heaps"]}, "a scope noted by code holds words only"),
    ({"term": TERM, "course": "CS201 Theory"}, "give code, or term and course"),
    ({"code": "CS 201"}, "code must be"),
    ({"exam_name": "final"}, "no ## Exam dates row of 'CS201' named 'final'"),
])
def test_a_scope_noted_by_code_rejects_bad_input_and_writes_nothing(home, root, change, needle):
    profile(root, exams=[MIDTERM])
    before = snapshot(root)
    fails(home, "scope", {**SETUP_SCOPE, **change}, needle)
    assert snapshot(root) == before


SCOPE_BASE = {"now": NOW, "term": TERM, "course": "CS201 Theory", "exam_name": "midterm", "exam_date": "2026-11-05",
              "words": WORDS, "in": ["Heaps"]}


@pytest.mark.parametrize("change, needle", [
    ({"exam_date": "2026-11-06"}, "no ## Exam dates row of 'CS201' named 'midterm' on 2026-11-06"),
    ({"exam_name": "final"}, "no ## Exam dates row of 'CS201' named 'final'"),
    ({"exam_date": "Nov 5"}, "exam_date must be a date"),
    ({"words": " "}, "words must be the student's words"),
    ({"words": "x" * 201}, "words must be the student's words"),
    ({"in": "Heaps"}, "in must be a list of names"),
    ({"out": ["a\nb"]}, "out[1] must be a one-line name"),
    ({"out": ["HEAPS"]}, "'Heaps' is in both in and out"),
    ({"unsure": ["heaps"]}, "'Heaps' is in both in and unsure"),
    ({"scope": []}, "unknown field 'scope'"),
    ({"course": "Nope 1"}, "has no course folder"),
])
def test_scope_rejects_bad_input_and_writes_nothing(home, root, change, needle):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM])
    before = snapshot(cdir)
    fails(home, "scope", {**SCOPE_BASE, **change}, needle)
    assert snapshot(cdir) == before


def test_scope_refuses_a_symlinked_scope_file_and_reads_it_as_empty(home, root, tmp_path):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root, exams=[MIDTERM])
    target = tmp_path / "elsewhere.md"
    target.write_text("## 2026-11-05 midterm\nwords: x\n- out: Heaps\n", encoding="utf-8")
    (cdir / ".state" / "scope.md").symlink_to(target)
    fails(home, "scope", SCOPE_BASE, "scope.md is a symlink")
    assert ok(home, "start", {"now": NOW})["scope"] is None
    assert target.read_text(encoding="utf-8").startswith("## 2026-11-05")


# --- setup sampler -------------------------------------------------------------------

def _setup_done(root: Path, date: str = "2026-10-01") -> None:
    path = root / ".state" / "profile.md"
    path.write_text(path.read_text(encoding="utf-8").replace("level:\n", f"level:\nsetup_done: {date}\n"),
                    encoding="utf-8")


def test_sampler_is_open_during_setup_with_every_axis_remaining(home, root):
    profile(root)
    before = snapshot(home)
    out = ok(home, "prefs", {})
    assert out["sampler"] == {"open": True, "started": False, "remaining": ["support", "frequency", "depth"]}
    assert snapshot(home) == before


def test_sampler_is_closed_for_users_who_finished_setup(home, root):
    profile(root)
    _setup_done(root)
    assert ok(home, "prefs", {})["sampler"] == {"open": False, "started": False, "remaining": []}


def test_sampler_choice_fills_a_default_axis_and_resumes_with_the_rest(home, root):
    profile(root)
    out = ok(home, "pref-event", {"event": "sampler", "axis": "support", "level": "example-first"})
    assert out["changed"] is True and out["line"] == "Noted for now: support example-first."
    assert out["axes"] == {**DEFAULT_AXES, "support": {"level": "example-first", "provenance": "sampler",
                                                       "wording": None}}
    # an interrupted setup resumes the remaining demonstrations from the saved state
    assert ok(home, "prefs", {})["sampler"] == {"open": True, "started": True, "remaining": ["frequency", "depth"]}


def _saved_axis(root: Path, axis: str, entry: dict) -> None:
    state = root / ".state" / "preferences.json"
    state.write_text(json.dumps({"version": 1, "axes": {**DEFAULT_AXES, axis: entry}}, indent=2) + "\n",
                     encoding="utf-8")


@pytest.mark.parametrize("setup", ["explicit", "learned", "legacy", "sampler"])
def test_sampler_never_overwrites_a_value_that_is_not_default(home, root, setup):
    if setup == "legacy":
        _legacy_profile(root, "fewer questions (2026-10-01)")
        ok(home, "pref-event", {"event": "legacy-import"})
    else:
        profile(root)
        if setup == "explicit":
            ok(home, "pref-event", {"event": "explicit", "axis": "frequency", "level": "every step",
                                    "wording": "ask me at every step"})
        elif setup == "learned":
            _saved_axis(root, "frequency", {"level": "every step", "provenance": "learned", "wording": None})
        else:
            ok(home, "pref-event", {"event": "sampler", "axis": "frequency", "level": "every step"})
    kept = ok(home, "prefs", {})["axes"]["frequency"]
    assert ok(home, "prefs", {})["sampler"]["remaining"] == ["support", "depth"]
    before = snapshot(home)
    out = ok(home, "pref-event", {"event": "sampler", "axis": "frequency", "level": "key decisions"})
    assert out["changed"] is False and out["axes"]["frequency"] == kept
    assert out["line"] == f"Kept: guiding-question frequency stays {kept['level']} ({setup})."
    assert snapshot(home) == before  # nothing rewritten


def test_unsaved_legacy_value_is_saved_but_never_overwritten_by_the_sampler(home, root):
    _legacy_profile(root, "fewer questions (2026-10-01)")
    out = ok(home, "pref-event", {"event": "sampler", "axis": "frequency", "level": "every step"})
    assert out["axes"] == LEGACY_AXES and out["saved"] is True
    assert json.loads((root / ".state" / "preferences.json").read_text(encoding="utf-8"))["axes"] == LEGACY_AXES


@pytest.mark.parametrize("payload", [{"event": "sampler", "axis": "support", "level": "try-first"},
                                     {"event": "sampler-skip"}])
def test_sampler_is_refused_after_setup(home, root, payload):
    profile(root)
    _setup_done(root)
    before = snapshot(home)
    fails(home, "pref-event", payload, "the sampler runs only during setup")
    assert snapshot(home) == before


def test_sampler_skip_keeps_completed_choices_and_ends_the_sampler(home, root):
    profile(root)
    ok(home, "pref-event", {"event": "sampler", "axis": "support", "level": "try-first"})
    out = ok(home, "pref-event", {"event": "sampler-skip"})
    assert out["changed"] is True
    assert out["line"] == "Sampler skipped. Unanswered settings stay at the defaults and adapt as you study."
    assert out["axes"] == {**DEFAULT_AXES, "support": {"level": "try-first", "provenance": "sampler",
                                                       "wording": None}}
    assert out["sampler"] == {"open": False, "started": True, "remaining": []}  # never offered again
    before = snapshot(home)
    again = ok(home, "pref-event", {"event": "sampler-skip"})
    assert again["changed"] is False and again["line"] == "Sampler already skipped."
    late = ok(home, "pref-event", {"event": "sampler", "axis": "depth", "level": "what-if"})
    assert late["changed"] is False and late["axes"]["depth"] == DEFAULT_AXES["depth"]
    assert late["line"] == "The sampler was skipped; settings unchanged."
    assert snapshot(home) == before


def test_sampler_skip_before_any_choice_saves_the_defaults(home, root):
    profile(root)
    out = ok(home, "pref-event", {"event": "sampler-skip"})
    assert out["axes"] == DEFAULT_AXES and out["saved"] is True
    assert ok(home, "prefs", {})["sampler"] == {"open": False, "started": False, "remaining": []}


def test_last_sampler_choice_ends_with_a_tentative_summary(home, root):
    _legacy_profile(root, "fewer questions (2026-10-01)")  # frequency is legacy: the sampler skips it
    ok(home, "pref-event", {"event": "sampler", "axis": "depth", "level": "what-if"})
    out = ok(home, "pref-event", {"event": "sampler", "axis": "support", "level": "example-first"})
    assert out["line"] == ("Tentative starting settings: support example-first, guiding-question frequency "
                           "checks only, guiding-question depth what-if. They keep adapting as you study.")
    assert out["sampler"] == {"open": False, "started": True, "remaining": []}
    assert out["axes"]["frequency"] == LEGACY_AXES["frequency"]


# --- Probe trials: one step toward more independent teaching (issue #41) -------------

@pytest.mark.parametrize("cell,choice,expected", [
    ("2026-11-05", None, True),                         # calm Standard
    ("unknown", None, True),                            # no exam date: Standard
    ("2026-10-19T00:00:00+03:00", None, False),         # Urgent within 48 hours
    ("2026-10-19T00:00:00+03:00", "Standard", False),   # Standard by choice, but within 48 hours of the exam
    ("2026-10-18", "Standard", False),                  # date-only exam tomorrow counts as within 48 hours
    ("2026-11-05", "Urgent", False),                    # Urgent by choice
])
def test_start_says_whether_the_session_may_give_preference_evidence(home, root, cell, choice, expected):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", cell)])
    payload = {"now": "2026-10-17T18:00:00+03:00", **({"choice": choice} if choice else {})}
    assert ok(home, "start", payload)["preference_session"] is expected


@pytest.mark.parametrize("exams,expected", [
    ([("CS201", "final", "2026-11-04")], False),                 # date-only, 2 days on: part of that day is within 48 h
    ([("CS201", "final", "2026-11-05")], True),                  # date-only, 3 days on: none of it is
    ([("CS201", "final", "2026-11-05"), ("MA101", "quiz", "2026-11-03")], False),  # another course's exam counts
    ([("CS201", "final", "2026-11-05"), ("MA101", "quiz", "2026-11-04T20:00:00+02:00")], False),  # 47 hours away
    ([("CS201", "final", "2026-11-05"), ("MA101", "quiz", "2026-11-04T22:00:00+02:00")], True),   # 49 hours away
    ([("CS201", "final", "2026-11-05"), ("MA101", "quiz", "2026-11-02T20:00:00+02:00")], True),   # already over
])
def test_no_preference_session_within_48_hours_of_any_exam(home, root, exams, expected):
    course(home, mastery=TWO_LEFT)
    course(home, "MA101 Calculus", mastery=TWO_LEFT)
    profile(root, exams=exams)
    out = ok(home, "start", {"now": "2026-11-02T21:00:00+02:00", "course": "CS201 Theory", "choice": "Standard"})
    assert out["class"]["class"] == "Standard" and out["preference_session"] is expected


DAY1 ="2026-10-17T09:00:00+03:00"
DAY1_EVENING = "2026-10-17T19:00:00+03:00"
DAY2 = "2026-10-18T09:00:00+03:00"
DAY3 = "2026-10-19T09:00:00+03:00"
ALL_AXES = ["support", "frequency", "depth"]


def pref(home: Path, event: str, session: str | None = None, **fields) -> dict:
    return ok(home, "pref-event", {"event": event, **({"session": session} if session else {}), **fields})


def test_an_eligible_session_counts_once_and_opens_one_probe(home, root):
    profile(root)
    before = ok(home, "prefs", {})
    assert before["trial"] is None and before["probe_axes"] == []  # no eligible session yet
    out = pref(home, "session", DAY1)
    assert out["changed"] is True and out["trial"] is None and out["probe_axes"] == ALL_AXES
    assert out["axes"] == DEFAULT_AXES
    saved = (root / ".state" / "preferences.json").read_bytes()
    again = pref(home, "session", DAY1)  # a rerun in the same session changes nothing
    assert again["changed"] is False and (root / ".state" / "preferences.json").read_bytes() == saved
    fails(home, "pref-event", {"event": "session", "session": "2026-10-16T09:00:00+03:00"}, "earlier")


def test_a_trial_moves_one_level_toward_independence_and_shows_while_it_runs(home, root):
    profile(root)
    pref(home, "session", DAY1)
    out = pref(home, "trial-start", DAY1, axis="frequency")
    trial = {"axis": "frequency", "from": "key decisions", "to": "every step", "evidence": []}
    assert out["changed"] is True and out["trial"] == trial
    assert out["axes"] == DEFAULT_AXES  # the saved level changes only on adoption
    assert out["probe_axes"] == []  # one probe per session, one active trial
    assert ok(home, "prefs", {})["trial"] == trial
    fails(home, "pref-event", {"event": "trial-start", "session": DAY1, "axis": "depth"}, "already running")
    nxt = pref(home, "session", DAY2)  # the trial continues: it is the next session's probe
    assert nxt["trial"] == trial and nxt["probe_axes"] == []


def test_adoption_needs_positive_evidence_in_two_sessions_on_different_days(home, root):
    profile(root)
    pref(home, "session", DAY1)
    pref(home, "trial-start", DAY1, axis="depth")
    first = pref(home, "positive", DAY1)
    assert first["trial"]["evidence"] == [DAY1] and first["axes"]["depth"] == DEFAULT_AXES["depth"]
    assert pref(home, "positive", DAY1)["changed"] is False  # a second answer in the same session adds nothing
    pref(home, "session", DAY2)
    neutral = pref(home, "neutral", DAY2)  # brief answers neither count nor reset
    assert neutral["changed"] is False and neutral["trial"]["evidence"] == [DAY1]
    pref(home, "session", DAY3)
    out = pref(home, "positive", DAY3)
    assert out["trial"] is None
    assert out["axes"] == {**DEFAULT_AXES, "depth": {"level": "what-if", "provenance": "learned", "wording": None}}
    assert out["line"] == "Saved for every course: guiding-question depth is now what-if."
    assert out["probe_axes"] == []  # adoption used this session's probe
    nxt = pref(home, "session", "2026-10-20T09:00:00+03:00")
    assert nxt["probe_axes"] == ["support", "frequency"]  # depth is at its most independent level


def test_positive_evidence_on_the_same_day_counts_once(home, root):
    profile(root)
    pref(home, "session", DAY1)
    pref(home, "trial-start", DAY1, axis="support")
    pref(home, "positive", DAY1)
    pref(home, "session", DAY1_EVENING)
    same_day = pref(home, "positive", DAY1_EVENING)
    assert same_day["changed"] is False and same_day["trial"]["evidence"] == [DAY1]
    assert same_day["axes"]["support"] == DEFAULT_AXES["support"]
    pref(home, "session", DAY2)
    assert pref(home, "positive", DAY2)["axes"]["support"]["level"] == "try-first"


def _reject(home: Path, session: str, axis: str = "frequency") -> dict:
    pref(home, "trial-start", session, axis=axis)
    return pref(home, "pushback", session)


def test_pushback_reverts_and_the_same_change_waits_one_then_two_sessions_then_stops(home, root):
    profile(root)
    days = iter(f"2026-10-{d:02d}T09:00:00+03:00" for d in range(17, 31))

    def session() -> tuple[str, dict]:
        s = next(days)
        return s, pref(home, "session", s)

    s, _ = session()
    pref(home, "trial-start", s, axis="frequency")
    pref(home, "positive", s)
    out = pref(home, "pushback", s)
    assert out["trial"] is None and out["axes"] == DEFAULT_AXES  # reverted at once
    assert out["probe_axes"] == []  # the session's probe is spent
    s, skipped = session()
    assert "frequency" not in skipped["probe_axes"] and "support" in skipped["probe_axes"]  # other changes stay open
    fails(home, "pref-event", {"event": "trial-start", "session": s, "axis": "frequency"}, "rejected recently")
    s, back = session()
    assert "frequency" in back["probe_axes"]
    again = _reject(home, s)  # the second rejection: positive evidence was reset, two sessions wait
    assert again["trial"] is None
    for _ in range(2):
        _, skipped = session()
        assert "frequency" not in skipped["probe_axes"]
    s, back = session()
    assert "frequency" in back["probe_axes"]
    third = _reject(home, s)
    assert third["line"].endswith("This change is not tried again unless the student asks.")
    for _ in range(4):
        s, later = session()
        assert "frequency" not in later["probe_axes"]
    fails(home, "pref-event", {"event": "trial-start", "session": s, "axis": "frequency"},
          "only the student can reopen it")
    reopened = pref(home, "reopen", axis="frequency")
    assert reopened["line"] == "Reopened: Mimir may try guiding-question frequency every step again."
    assert "frequency" in reopened["probe_axes"]


def test_sessions_near_an_exam_give_no_evidence_run_no_probe_and_do_not_advance_cool_downs(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-10-21T09:00:00+03:00")])
    assert ok(home, "start", {"now": DAY1})["preference_session"] is True
    pref(home, "session", DAY1)
    _reject(home, DAY1)  # the first rejection: skip one eligible session
    near = "2026-10-19T18:00:00+03:00"  # Standard by choice, 39 hours before the exam
    assert ok(home, "start", {"now": near, "choice": "Standard"})["preference_session"] is False
    before = snapshot(home)
    for payload in [{"event": "trial-start", "session": near, "axis": "support"},
                    {"event": "positive", "session": near}, {"event": "frustration", "session": near}]:
        fails(home, "pref-event", payload, "no preference evidence")
    assert snapshot(home) == before
    after = pref(home, "session", "2026-10-22T09:00:00+03:00")  # the first eligible session after the rejection
    assert "frequency" not in after["probe_axes"]  # the near-exam session did not count as the skipped one


def test_a_running_trial_is_paused_outside_the_counted_session(home, root):
    course(home, mastery=TWO_LEFT)
    profile(root, exams=[("CS201", "final", "2026-10-21T09:00:00+03:00")])
    assert ok(home, "prefs", {})["trial_paused"] is False  # no trial at all
    pref(home, "session", DAY1)
    started = pref(home, "trial-start", DAY1, axis="depth")
    assert started["trial"]["to"] == "what-if" and started["trial_paused"] is False  # applies in this session
    near = "2026-10-19T18:00:00+03:00"  # Standard by choice, 39 hours before the exam: no session event
    assert ok(home, "start", {"now": near, "choice": "Standard"})["preference_session"] is False
    paused = ok(home, "prefs", {})
    assert paused["trial"]["to"] == "what-if" and paused["trial_paused"] is True  # teach at the saved level
    assert paused["axes"]["depth"] == DEFAULT_AXES["depth"]
    resumed = pref(home, "session", "2026-10-22T09:00:00+03:00")
    assert resumed["trial"]["to"] == "what-if" and resumed["trial_paused"] is False


def test_explicit_values_are_never_probed_and_an_explicit_request_ends_a_trial_on_its_axis(home, root):
    profile(root)
    pref(home, "explicit", axis="support", level="example-first", wording="always show an example first")
    out = pref(home, "session", DAY1)
    assert out["probe_axes"] == ["frequency", "depth"]
    fails(home, "pref-event", {"event": "trial-start", "session": DAY1, "axis": "support"}, "standing instruction")
    fails(home, "pref-event", {"event": "reopen", "axis": "support"}, "standing instruction")
    pref(home, "trial-start", DAY1, axis="depth")
    ended = pref(home, "explicit", axis="depth", level="why", wording="keep asking me why")
    assert ended["trial"] is None and ended["axes"]["depth"]["provenance"] == "explicit"
    pref(home, "session", DAY2)
    assert ok(home, "prefs", {})["probe_axes"] == ["frequency"]  # no rejection was counted for depth


def test_frustration_in_two_separate_sessions_offers_fewer_questions_once(home, root):
    profile(root)
    pref(home, "session", DAY1)
    first = pref(home, "frustration", DAY1)
    assert first["offer"] is False
    assert pref(home, "frustration", DAY1)["offer"] is False  # a second override in the same session
    pref(home, "session", DAY2)
    second = pref(home, "frustration", DAY2)
    assert second["offer"] is True and second["line"] == "Want fewer questions from now on?"
    assert second["axes"] == DEFAULT_AXES  # the offer changes nothing; a yes is an explicit request
    pref(home, "session", DAY3)
    assert pref(home, "frustration", DAY3)["offer"] is False  # asked once only


def test_no_offer_when_questions_are_already_at_checks_only(home, root):
    _legacy_profile(root, "fewer questions (2026-10-01)")
    for s in (DAY1, DAY2):
        pref(home, "session", s)
        assert pref(home, "frustration", s)["offer"] is False


@pytest.mark.parametrize("payload,needle", [
    ({"event": "session"}, "session must be"),
    ({"event": "session", "session": "2026-10-17"}, "session must be"),
    ({"event": "session", "session": "2026-10-17T09:00:00"}, "session must be"),  # no offset
    ({"event": "session", "session": DAY1, "axis": "depth"}, "axis"),
    ({"event": "trial-start", "session": DAY1, "axis": "pace"}, "no preference evidence"),
    ({"event": "positive", "session": DAY1}, "no preference evidence"),
    ({"event": "neutral", "session": DAY1, "level": "why"}, "level"),
    ({"event": "reopen", "axis": "pace"}, "axis must be"),
    ({"event": "reopen", "axis": "depth", "session": DAY1}, "session"),
    ({"event": "frustration"}, "session must be"),
])
def test_probe_events_reject_invalid_input_and_write_nothing(home, root, payload, needle):
    profile(root)
    before = snapshot(home)
    fails(home, "pref-event", payload, needle)
    assert snapshot(home) == before


def test_evidence_needs_a_running_trial(home, root):
    profile(root)
    pref(home, "session", DAY1)
    for event in ("positive", "neutral", "pushback"):
        fails(home, "pref-event", {"event": event, "session": DAY1}, "no trial is running")
    fails(home, "pref-event", {"event": "trial-start", "session": DAY1, "axis": "pace"}, "axis must be")
    assert pref(home, "reopen", axis="depth")["changed"] is False


@pytest.mark.parametrize("extra", [
    {"trial": {"axis": "depth", "from": "why", "to": "next step", "evidence": []}},   # a move toward more guided
    {"trial": {"axis": "depth", "from": "next step", "to": "why", "evidence": []}},   # from is not the saved level
    {"trial": {"axis": "depth", "from": "why", "to": "what-if", "evidence": ["felt keen"]}},
    {"sessions": {"count": -1, "current": None, "probed": None}},
    {"transitions": {"depth: why > what-if": {"rejections": 4, "next": 0}}},
    {"transitions": {"depth: what-if > why": {"rejections": 1, "next": 0}}},
    {"frustration": {"count": 1, "last": None, "offered": "no"}},
    {"notes": "seemed tired"},
])
def test_damaged_probe_state_is_refused(home, root, extra):
    profile(root)
    (root / ".state" / "preferences.json").write_text(json.dumps({"version": 1, "axes": DEFAULT_AXES, **extra}),
                                                      encoding="utf-8")
    fails(home, "prefs", {}, "preferences.json is damaged")


def test_probe_state_survives_a_new_conversation_byte_for_byte(home, root):
    profile(root)
    pref(home, "session", DAY1)
    pref(home, "trial-start", DAY1, axis="support")
    saved = (root / ".state" / "preferences.json").read_bytes()
    state = json.loads(saved)
    assert state["trial"]["to"] == "try-first" and state["sessions"]["count"] == 1
    assert ok(home, "prefs", {})["trial"] == state["trial"]
    assert pref(home, "session", DAY1)["changed"] is False
    assert (root / ".state" / "preferences.json").read_bytes() == saved


# --- what's-new line for existing users (issue #43) ------------------------------------

WHATS_NEW = "New: sessions run until you say 'end session'. You can also ask to cram or to study normally."


def test_existing_user_gets_the_whats_new_line_at_the_first_session(home, root):
    profile(root)
    _setup_done(root)  # setup finished before the update: no seen marker
    before = snapshot(home)
    assert ok(home, "prefs", {})["whats_new"] == WHATS_NEW
    assert snapshot(home) == before  # prefs stays read-only


def test_whats_new_line_is_shown_once_and_never_again(home, root):
    _legacy_profile(root, "fewer questions (2026-10-01)")
    _setup_done(root)
    out = ok(home, "pref-event", {"event": "whats-new-seen"})
    assert out["changed"] is True and out["whats_new"] is None
    assert out["axes"] == LEGACY_AXES  # the settings are untouched; the legacy value is saved with the marker
    state = json.loads((root / ".state" / "preferences.json").read_text(encoding="utf-8"))
    assert state["whats_new_seen"] is True  # the global seen marker lives in the preference state
    before = snapshot(home)
    for _ in range(2):  # later sessions
        assert ok(home, "prefs", {})["whats_new"] is None
    again = ok(home, "pref-event", {"event": "whats-new-seen"})
    assert again["changed"] is False and again["whats_new"] is None
    assert snapshot(home) == before  # a rerun rewrites nothing


def test_a_user_with_only_a_lazy_setup_counts_as_existing(home, root):
    cdir = course(home, mastery=TWO_LEFT)
    profile(root)  # no setup_done: the earlier sessions came from a lazy setup
    (cdir / ".state" / "logs").mkdir(exist_ok=True)
    (cdir / ".state" / "logs" / "2026-10-01-0900.md").write_text("## Session\nstarted: 2026-10-01T09:00:00+03:00\n",
                                                                  encoding="utf-8")
    assert ok(home, "prefs", {})["whats_new"] == WHATS_NEW
    _setup_done(root, "2026-10-17")  # running setup later does not hide it either
    assert ok(home, "prefs", {})["whats_new"] == WHATS_NEW


def test_a_new_lazy_user_is_marked_seen_at_the_first_session_and_never_sees_it(home, root):
    cdir = course(home, mastery=TWO_LEFT)  # just filed by the lazy setup: no session log yet
    profile(root)
    assert ok(home, "prefs", {})["whats_new"] is None
    ok(home, "pref-event", {"event": "whats-new-seen"})  # every first session marks it seen
    (cdir / ".state" / "logs").mkdir(exist_ok=True)
    (cdir / ".state" / "logs" / "2026-10-17-0900.md").write_text("started: 2026-10-17T09:00:00+03:00\n",
                                                                  encoding="utf-8")
    assert ok(home, "prefs", {})["whats_new"] is None


def test_new_users_never_see_the_whats_new_line(home, root):
    profile(root)  # a new user in setup: no setup_done yet
    assert ok(home, "prefs", {})["whats_new"] is None
    ok(home, "pref-event", {"event": "sampler-skip"})
    out = ok(home, "pref-event", {"event": "whats-new-seen"})  # setup marks it seen before setup_done
    assert out["changed"] is True and out["whats_new"] is None
    _setup_done(root, "2026-10-17")
    assert ok(home, "prefs", {})["whats_new"] is None  # first study session after setup
    assert ok(home, "prefs", {})["sampler"]["open"] is False


# --- motion level (issue #91): saved in the profile, never a teaching setting ---------------

def _motion(root: Path, line: str) -> None:
    path = root / ".state" / "profile.md"
    path.write_text(path.read_text(encoding="utf-8").replace("level:\n", f"level:\n{line}\n"), encoding="utf-8")


def test_prefs_reports_no_motion_level_for_a_student_who_never_answered(home, root):
    """The template's empty line and an unknown value both read as not chosen, so the session asks."""
    assert ok(home, "prefs", {})["motion"] is None  # fresh workspace: the template's `motion:` line
    profile(root)
    _setup_done(root)
    before = snapshot(home)
    assert ok(home, "prefs", {})["motion"] is None
    assert snapshot(home) == before  # prefs stays read-only
    _motion(root, "motion: lots")
    assert ok(home, "prefs", {})["motion"] is None


@pytest.mark.parametrize("level", ["none", "gentle", "full"])
def test_prefs_and_pref_events_report_the_saved_motion_level(home, root, level):
    profile(root)
    _setup_done(root)
    _motion(root, f"motion: {level}")
    assert ok(home, "prefs", {})["motion"] == level
    out = ok(home, "pref-event", {"event": "whats-new-seen"})
    assert out["motion"] == level
    assert "motion" not in json.loads((root / ".state" / "preferences.json").read_text(encoding="utf-8"))
