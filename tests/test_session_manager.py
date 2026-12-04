"""SessionManager 持久化注册表 / 过期清理测试。"""

import json
import time
from unittest.mock import MagicMock

import pytest

from src.core.session.manager import RECOVERED_TTL_SECONDS, SessionManager


def _write(path, records):
    path.write_text(json.dumps({"sessions": records}), encoding="utf-8")


def _read_ids(path):
    return [r["id"] for r in json.loads(path.read_text(encoding="utf-8"))["sessions"]]


class TestRecoveredTTL:
    def test_stale_records_pruned_on_load(self, tmp_path):
        """超过 max age 的遗留记录在加载时丢弃并回写文件。"""
        now = time.time()
        p = tmp_path / "sessions.json"
        _write(
            p,
            [
                {"id": "fresh", "fingerprint": "native", "created_at_ts": now - 100},
                {"id": "stale", "fingerprint": "native", "created_at_ts": now - 4000},
                {"id": "legacy-no-ts", "fingerprint": "native"},
                {
                    "id": "absolute-stale",
                    "fingerprint": "native",
                    "updated_at": now - RECOVERED_TTL_SECONDS - 100,
                },
            ],
        )
        sm = SessionManager(pool=None, persist_file=str(p), session_max_age=1800)
        ids = [r["id"] for r in sm.recovered_sessions()]
        assert ids == ["fresh"]
        # 文件同步裁剪，避免僵尸记录无限累积
        assert _read_ids(p) == ["fresh"]

    def test_clear_recovered(self, tmp_path):
        p = tmp_path / "sessions.json"
        _write(p, [{"id": "a", "fingerprint": "native", "created_at_ts": time.time()}])
        sm = SessionManager(pool=None, persist_file=str(p))
        assert sm.clear_recovered() == 1
        assert sm.recovered_sessions() == []
        assert json.loads(p.read_text(encoding="utf-8"))["sessions"] == []


class TestDeleteExpiredRecovered:
    def test_delete_expired_prunes_recovered_memory_and_file(self, tmp_path):
        """cleanup 循环必须同时清理注册表中的遗留记录（文件+内存）。"""
        now = time.time()
        p = tmp_path / "sessions.json"
        _write(
            p,
            [
                {"id": "keep", "fingerprint": "native", "created_at_ts": now - 10},
                {"id": "expired", "fingerprint": "native", "created_at_ts": now - 5000},
            ],
        )
        sm = SessionManager(pool=None, persist_file=str(p), session_max_age=10**9)
        assert {r["id"] for r in sm.recovered_sessions()} == {"keep", "expired"}

        assert sm.delete_expired(max_idle_seconds=10**9, max_age_seconds=1800) == 1
        assert [r["id"] for r in sm.recovered_sessions()] == ["keep"]
        assert _read_ids(p) == ["keep"]

    def test_save_does_not_resurrect_stale_recovered(self, tmp_path):
        p = tmp_path / "sessions.json"
        now = time.time()
        _write(p, [{"id": "old", "fingerprint": "native", "created_at_ts": now - 9000}])
        sm = SessionManager(pool=None, persist_file=str(p), session_max_age=1800)
        sm._save_persisted()
        assert _read_ids(p) == []


class TestDeleteExpiredLive:
    def test_delete_expired_skips_active_session(self):
        sm = SessionManager(MagicMock(), session_ttl=3600)
        s = sm.create("active", "native", None, None, MagicMock())
        s.begin_operation()
        try:
            assert sm.delete_expired(max_idle_seconds=-1) == 0
            assert sm.get("active") is s
        finally:
            s.end_operation()
        assert sm.delete_expired(max_idle_seconds=-1) == 1

    def test_delete_expired_by_max_age(self):
        sm = SessionManager(MagicMock(), session_max_age=10)
        s = sm.create("aged", "native", None, None, MagicMock())
        s._created_at = time.monotonic() - 11
        assert sm.delete_expired(max_idle_seconds=10**9) == 1
        assert "aged" not in sm._sessions

    def test_leaked_active_ops_reclaimed_then_deleted(self, tmp_path):
        """线程卡死导致 active_ops 不归零时，超过 op_timeout 应回收并清理会话。"""
        p = tmp_path / "sessions.json"
        sm = SessionManager(MagicMock(), persist_file=str(p), op_timeout=10)
        s = sm.create("stuck", "native", None, None, MagicMock())
        s.begin_operation()
        # 模拟 end_operation 永远不会执行（线程卡死）
        s._active_op_since = time.monotonic() - 11
        assert s.is_active is True

        assert sm.delete_expired(max_idle_seconds=-1) == 1
        assert s.is_active is False
        assert "stuck" not in sm._sessions
        sm2 = SessionManager(pool=None, persist_file=str(p))
        assert "stuck" not in [r["id"] for r in sm2.recovered_sessions()]


class TestDeleteRobustness:
    def test_delete_survives_close_failure(self, tmp_path):
        """关闭标签页失败（detached frame/TypeError）不能阻断会话删除与持久化。"""
        p = tmp_path / "sessions.json"
        sm = SessionManager(MagicMock(), persist_file=str(p))
        s = sm.create("broken", "native", None, None, MagicMock())
        s.close = MagicMock(side_effect=TypeError("_stop_messenger() takes 1 positional argument"))
        assert "broken" in _read_ids(p)

        sm.delete("broken")

        assert "broken" not in sm._sessions
        assert "broken" not in _read_ids(p)

    def test_persisted_record_contains_wall_clock_timestamps(self, tmp_path):
        p = tmp_path / "sessions.json"
        sm = SessionManager(MagicMock(), persist_file=str(p))
        sm.create("ts", "native", None, None, MagicMock())
        rec = json.loads(p.read_text(encoding="utf-8"))["sessions"][0]
        assert rec["created_at_ts"] > 0
        assert rec["last_used_at_ts"] > 0
        assert rec["updated_at"] > 0


@pytest.mark.parametrize(
    "record,expired",
    [
        ({"id": "a", "created_at_ts": time.time()}, False),
        ({"id": "a", "created_at_ts": time.time() - 4000}, True),
        ({"id": "a"}, True),
        ({"id": "a", "updated_at": time.time()}, False),
    ],
)
def test_record_expired_matrix(record, expired):
    sm = SessionManager(pool=None, session_max_age=1800)
    assert sm._record_expired(record, time.time()) is expired
