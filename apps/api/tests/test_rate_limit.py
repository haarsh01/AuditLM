"""``rate_limit.check_and_increment`` (Phase 8) — a fixed-window Postgres-backed counter."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

import auditlm_api.rate_limit as rate_limit_module
from auditlm_api.rate_limit import RateLimitExceededError, check_and_increment


class TestCheckAndIncrement:
    def test_under_the_limit_does_not_raise(self, db_session: Session) -> None:
        for _ in range(3):
            check_and_increment(db_session, principal_id="p1", action="test", limit=5)

    def test_exceeding_the_limit_raises(self, db_session: Session) -> None:
        for _ in range(2):
            check_and_increment(db_session, principal_id="p1", action="test", limit=2)
        with pytest.raises(RateLimitExceededError):
            check_and_increment(db_session, principal_id="p1", action="test", limit=2)

    def test_different_principals_have_independent_counters(self, db_session: Session) -> None:
        check_and_increment(db_session, principal_id="p1", action="test", limit=1)
        check_and_increment(db_session, principal_id="p2", action="test", limit=1)  # must not raise

    def test_different_actions_have_independent_counters(self, db_session: Session) -> None:
        check_and_increment(db_session, principal_id="p1", action="a", limit=1)
        check_and_increment(db_session, principal_id="p1", action="b", limit=1)  # must not raise

    def test_a_new_window_resets_the_counter(
        self, db_session: Session, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class _FixedDatetime(datetime):
            _now: _FixedDatetime

            @classmethod
            def now(cls, tz: object = None) -> _FixedDatetime:  # noqa: ARG003
                return cls._now

        _FixedDatetime._now = _FixedDatetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
        monkeypatch.setattr(rate_limit_module, "datetime", _FixedDatetime)
        check_and_increment(
            db_session, principal_id="p1", action="test", limit=1, window_seconds=60
        )
        with pytest.raises(RateLimitExceededError):
            check_and_increment(
                db_session, principal_id="p1", action="test", limit=1, window_seconds=60
            )

        # Advance past the 60s window boundary — a fresh bucket, so the counter resets.
        _FixedDatetime._now = _FixedDatetime(2026, 1, 1, 0, 1, 5, tzinfo=UTC)
        check_and_increment(
            db_session, principal_id="p1", action="test", limit=1, window_seconds=60
        )  # must not raise — new window
