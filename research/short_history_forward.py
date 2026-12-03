"""Isolated daily BIST short-history forward marks; never place orders."""
from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import pandas as pd

import calendar_tr as calendar
from short_history_research import WINDOWS, advance

TZ = ZoneInfo("Europe/Istanbul")
CLOSE_SAFE = time(18, 30)
BATCH_SIZE = 16
DUE_SLOTS = BATCH_SIZE // 2
RECORDED_ROSTER_DATES = 5
LOOKBACK_DAYS = max(WINDOWS) * 2 + 40
SCHEMA = "BIST.short_history_forward.v1"
RULE_IDS = tuple(f"mom_{n}{'_reverse' if reverse else ''}" for n in WINDOWS for reverse in (False, True))


def completed_session(now, *, probe=False):
    if now.tzinfo is None:
        raise ValueError("timezone-aware clock required")
    local = now.astimezone(TZ)
    day = local.date()
    if calendar.is_session(day) and local.time() >= CLOSE_SAFE:
        return day
    if not probe:
        return None
    day -= timedelta(days=1)
    while not calendar.is_session(day):
        day -= timedelta(days=1)
    return day


def recorded_roster(root, session):
    root = Path(root)
    sources = [root / "data/snapshots_eod.csv"]
    sources += sorted((root / "data/monthly_snapshots").glob("*.csv.gz"))[-2:]
    dates = {}
    cutoff = session.isoformat()
    for path in sources:
        if not path.is_file():
            continue
        data = pd.read_csv(path, usecols=["tarih", "ticker"], dtype=str)
        for day, ticker in data.itertuples(index=False, name=None):
            if (isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
                    and day <= cutoff and isinstance(ticker, str)
                    and re.fullmatch(r"[A-Z0-9]{2,12}", ticker)):
                dates.setdefault(day, set()).add(ticker)
    recent = sorted(dates)[-RECORDED_ROSTER_DATES:]
    if not recent:
        return [], None
    # A partial monthly snapshot must not erase the existing research queue.
    return sorted(set().union(*(dates[day] for day in recent))), recent[-1]


def select_batch(state, roster, session, limit=BATCH_SIZE):
    if not 1 <= limit <= BATCH_SIZE:
        raise ValueError("batch outside budget")
    tracks = state.get("short_history_research", {}).get("assets", {})
    attempts = state.get("attempts", {})
    due = []
    carried = set()
    for symbol, track in tracks.items():
        exits = [c["pending"]["exit"] for c in track["rules"].values() if c.get("pending")]
        if exits:
            carried.add(symbol)
            if min(exits) <= session.isoformat():
                due.append(symbol)
    order = lambda symbol: (attempts.get(symbol, {}).get("session", ""), symbol)
    reserved = sorted(due, key=order)[:min(DUE_SLOTS, max(1, limit // 2))]
    aged = sorted((set(roster) | carried) - set(reserved), key=order)
    return reserved + aged[:limit - len(reserved)]


def _current_frame(frame, session):
    if frame is None or frame.empty or "close" not in frame or frame.index.has_duplicates:
        return None
    closes = pd.to_numeric(frame["close"], errors="coerce").sort_index()
    day = pd.Timestamp(session)
    if getattr(closes.index, "tz", None) is not None:
        return None
    closes = closes.loc[closes.index <= day]
    if day not in closes.index or not (0 < closes.loc[day] < float("inf")):
        return None
    return closes.to_frame()


def _load(symbols, session, download):
    start = (session - timedelta(days=LOOKBACK_DAYS)).isoformat()
    end = (session + timedelta(days=1)).isoformat()
    raw = download(symbols, start, end, min_rows=1, batch_size=BATCH_SIZE, threaded=False)
    prepared = {s: _current_frame(raw.get(s), session) for s in symbols}
    return {s: frame for s, frame in prepared.items() if frame is not None}


def _coverage(state, roster):
    tracks = state.get("short_history_research", {}).get("assets", {})
    present = {s: tracks.get(s, {}).get("rules", {}) for s in roster}
    registered = sum(c.get("last_registered") is not None for rules in present.values() for c in rules.values())
    planned = len(roster) * len(RULE_IDS)
    return {
        "planned_rule_cells": planned,
        "registered_rule_cells": registered,
        "unregistered_rule_cells": planned - registered,
        "pending_rule_cells": sum(bool(c.get("pending")) for rules in present.values() for c in rules.values()),
        "gross_marked_rule_cells": sum(c.get("n", 0) > 0 for rules in present.values() for c in rules.values()),
        "gross_marks_including_flat": sum(c.get("n", 0) for rules in present.values() for c in rules.values()),
        "marks_missing": sum(c.get("missing", 0) for rules in present.values() for c in rules.values()),
        "never_attempted_assets": len(set(roster) - set(state.get("attempts", {}))),
    }


def tick(state, roster, roster_asof, now, download, *, observed_clock=None):
    session = completed_session(now)
    if session is None:
        return {"status": "NO_CURRENT_COMPLETED_BIST_SESSION", "provider_batch_calls": 0}
    day = session.isoformat()
    if state.get("last_attempted_session", "") > day:
        raise ValueError("RESEARCH_SESSION_CLOCK_REWIND")
    if state.get("last_attempted_session") == day:
        return {"status": "SESSION_ALREADY_ATTEMPTED", "provider_batch_calls": 0}
    if not roster:
        return {"status": "WAITING_RECORDED_ROSTER", "provider_batch_calls": 0}
    symbols = select_batch(state, roster, session)
    try:
        frames = _load(symbols, session, download)
        error = None
    except Exception as exc:
        frames, error = {}, type(exc).__name__
    # Production records acquisition completion, not the pre-download clock.
    actual_observed = (observed_clock() if observed_clock else now).astimezone(timezone.utc).isoformat()
    advance(state, list(frames), frames, session, calendar.add_sessions, calendar.sessions_between)
    attempts = state.setdefault("attempts", {})
    tracks = state.get("short_history_research", {}).get("assets", {})
    for symbol in symbols:
        frame = frames.get(symbol)
        if frame is None:
            attempts[symbol] = {"session": day, "status": "WAITING_CURRENT_SOURCE_CLOSE"}
            # No stale or absent source can consume a pending mark.
            continue
        applied = tracks.get(symbol, {}).get("rules", {})
        pending = 0
        for cell in applied.values():
            mark = cell.get("pending")
            if mark:
                pending += 1
                if mark["registered"] == day:
                    mark.setdefault("first_observed_utc", actual_observed)
        digest = sha256(frame.to_csv().encode()).hexdigest()
        attempts[symbol] = {
            "session": day, "status": "OBSERVING_OR_MARKING" if pending else "WAITING_CONTIGUOUS_HISTORY",
            "adjusted_close_sha256": digest, "bars": len(frame),
        }
    state["last_attempted_session"] = day
    summary = {
        "status": "OBSERVED_CURRENT_EXACT_CLOSES" if frames else "WAITING_CURRENT_SOURCE_CLOSE",
        "session": day, "captured_utc": actual_observed, "source": "YAHOO_BIST_ADJUSTED_DAILY",
        "provider_batch_calls": 1, "provider_error_type": error,
        "universe_basis": "RECENT_RECORDED_LOCAL_ROSTERS_UNION_NOT_PIT", "universe_asof": roster_asof,
        "universe_size": len(roster), "attempted_symbols": symbols,
        "exact_close_assets": len(frames), "waiting_current_close_assets": len(symbols) - len(frames),
        "research_only": True, "broker_orders": False, "paper_approved": False,
        "gross_reference_marks_not_costed_or_fills": True, "coverage": _coverage(state, roster),
    }
    state["last_summary"] = summary
    return summary


def _write(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--state", type=Path)
    mode.add_argument("--probe", action="store_true", help="Read three exact Yahoo closes, no state writes")
    args = parser.parse_args()
    from market_data import download_history

    now = datetime.now(timezone.utc)
    if args.probe:
        day = completed_session(now, probe=True)
        symbols = ["ASELS", "SISE", "THYAO"]
        try:
            frames = _load(symbols, day, download_history)
        except Exception as exc:
            print(json.dumps({"read_only":True,"session":day.isoformat(),"status":type(exc).__name__}))
        else:
            print(json.dumps({"read_only":True,"session":day.isoformat(),"status":"EXACT_CLOSES_FOUND" if frames else "WAITING_CURRENT_SOURCE_CLOSE","exact_close_symbols":sorted(frames),"provider_batch_calls":1}))
        return
    if completed_session(now) is None:
        print(json.dumps({"status":"NO_CURRENT_COMPLETED_BIST_SESSION","provider_batch_calls":0}))
        return
    path = args.state
    state = json.loads(path.read_text()) if path.exists() else {"schema": SCHEMA}
    if state.get("schema") != SCHEMA:
        raise ValueError("UNKNOWN_RESEARCH_STATE_SCHEMA")
    roster, asof = recorded_roster(args.root, completed_session(now))
    result = tick(state, roster, asof, now, download_history, observed_clock=lambda: datetime.now(timezone.utc))
    if result["provider_batch_calls"]:
        _write(path, state)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
