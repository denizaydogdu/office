"""Local job history. Only fixed labels, opaque IDs, counts and timestamps cross this boundary.

No decisions depend on this secondary record. Keep it for the life of the job without a timer.

A file without a `schema` key is version 1, the only version so far; Office v1.0.0 wrote the same shape, so going back
needs no conversion. A change an older reader would refuse (a new event name or field) must add `"schema": 2`: this
reader refuses such a file by name and never writes over it.
"""
from datetime import datetime, timezone
import json
import os
import re
import sys

import jobs
import names
import records

R = names.RECORD_KEYS
EVENTS = frozenset("""
queued starting running resumed review_started review_approved review_fix review_missing
check_started check_recovered check_unknown check_refused check_passed check_failed
approval_requested approved not_approved done stuck failed cancelled usage
""".split())
MODELS = {"opus", "haiku", "sonnet", "fable", "codex", "external", "other", "owner"}
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?(?:\+00:00)?")
NUMBER = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,8})?")


def reference(name):
    return records.digest(jobs.check_name(name))[:24]


def _path(state, ref):
    folder = os.path.join(state, "history")
    path = os.path.join(folder, ref + ".json")
    if os.path.islink(folder) or os.path.islink(path):
        raise jobs.JobError("linked job history")
    return path


def _read(path, ref):
    if not os.path.lexists(path):
        return []
    if not os.path.isfile(path):
        raise jobs.JobError("invalid job history path")
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
        if isinstance(data, dict) and "schema" in data:
            raise jobs.JobError("job history written by a newer office version")
        if set(data) != {"job", "events"} or data["job"] != ref or not isinstance(data["events"], list):
            raise ValueError
        for row in data["events"]:
            if row["event"] not in EVENTS or not STAMP.fullmatch(row["at"]):
                raise ValueError
            for key, value in row.items():
                if key in ("event", "at"):
                    continue
                if key == "model" and value in MODELS:
                    continue
                if key in ("attempt", "round", "passed", "total", "calls") and type(value) is int and value >= 0:
                    continue
                if key == "spent_usd" and NUMBER.fullmatch(value):
                    continue
                if key == "completed" and STAMP.fullmatch(value):
                    continue
                raise ValueError
        return data["events"]
    except (ValueError, KeyError, TypeError, RecursionError):
        raise jobs.JobError("invalid job history") from None


def _model(rec):
    if rec.get(R.STEP_KIND) == names.STEP.APPROVAL:
        return "owner"
    if rec.get(R.REVIEW_RUNNER) == "codex":
        return "codex"
    if rec.get(R.EXTERNAL_CODER) and rec.get(R.EXTERNAL_STATE) != names.EXTERNAL_STATE.CLAUDE:
        return "external"
    model = rec.get(R.MODEL)
    return model if isinstance(model, str) and model in {"opus", "haiku", "sonnet", "fable"} else "other"


def record(state, name, event, *, attempt=None, completed=None, proof=None):
    """Append one transition under the office lock. A failed history write never retries a worker."""
    if not state:
        return
    try:
        with jobs.locked():
            rec = records.load(state, name)
            if not rec:
                return
            ref = reference(name)
            path = _path(state, ref)
            events = _read(path, ref)
            if event not in EVENTS:
                raise ValueError
            row = {"event": event}
            if event in ("starting", "running", "review_started", "resumed"):
                row["model"] = _model(rec)
            for key, raw in (("attempt", attempt), ("round", rec.get(R.REVIEW_ROUNDS)),
                             ("calls", rec.get(R.CALLS)), ("passed", (proof or {}).get("passed")),
                             ("total", (proof or {}).get("total"))):
                if re.fullmatch(r"[0-9]{1,12}", str(raw)):
                    row[key] = int(raw)
            cost = rec.get(R.SPENT_USD)
            if isinstance(cost, str) and NUMBER.fullmatch(cost):
                row["spent_usd"] = cost
            if completed is not None:
                row["completed"] = completed.replace(tzinfo=None).isoformat(timespec="seconds")
            if events and dict(events[-1], at=None) == dict(row, at=None):
                return
            row["at"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            events.append(row)
            records._write(path, {"job": ref, "events": events})
    except (jobs.JobError, OSError, ValueError, TypeError) as exc:
        print(f"office: history write failed ({type(exc).__name__})", file=sys.stderr)


def timeline(state, name):
    """Include siblings only when both the job record and the saved workflow agree."""
    import akis
    name = jobs.check_name(name)
    with jobs.locked():
        rec = records.load(state, name)
        if not rec:
            raise jobs.JobError("unknown job")
        group = rec.get(R.WORKFLOW)
        workflow = akis.load_state(state, group) if group else None
        members = [name]
        if workflow:
            steps = [n for step in workflow["adimlar"] for n in step["isler"]]
            if name in steps:
                members = list(dict.fromkeys(n for n in steps if records.server_value(state, n, R.WORKFLOW) == group))
        events, missing = [], []
        for member in members:
            ref = reference(member)
            rows = _read(_path(state, ref), ref)
            if not rows:
                missing.append(ref)
            events.extend(dict(row, job=ref) for row in rows)
        return {"job": reference(name), "events": sorted(events, key=lambda row: row["at"]),
                "missing": missing}
