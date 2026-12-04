"""SessionManager — 会话生命周期管理与持久化注册表。"""

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

from DrissionPage import Chromium
from loguru import logger

from src.config.settings import MAX_SESSIONS, SESSION_MAX_AGE, SESSION_OP_TIMEOUT, SESSION_TTL
from src.core.fingerprint import FingerprintManager
from src.core.session.events import publish_event
from src.core.session.session import Session

# 遗留会话记录绝对保留上限（7 天）：即使 max age 被配置为 0（禁用）也不会无限累积
RECOVERED_TTL_SECONDS = 7 * 86400


class SessionManager:
    def __init__(
        self,
        pool: Any,
        max_sessions: int = MAX_SESSIONS,
        session_ttl: int = SESSION_TTL,
        persist_file: Optional[str] = None,
        session_max_age: int = SESSION_MAX_AGE,
        op_timeout: int = SESSION_OP_TIMEOUT,
    ):
        self._pool = pool
        self._sessions: Dict[str, Session] = {}
        self._max_sessions = max_sessions
        self._session_ttl = session_ttl
        self._session_max_age = session_max_age
        self._op_timeout = op_timeout
        self._persist_file = persist_file
        self._recovered: Dict[str, Dict[str, Any]] = {}
        # 保护 _sessions/_recovered 与持久化文件；Session 自身另有操作锁。
        self._lock = threading.RLock()
        self._load_persisted()

    @property
    def pool(self) -> Any:
        """浏览器实例池（供 services 层做实例路由）。"""
        return self._pool

    # ---------- P2-9 会话持久化 ----------

    def _load_persisted(self) -> None:
        """启动时加载持久化的会话注册表（供恢复/列出）。

        超过会话 max age（或 7 天绝对上限）的遗留记录视为过期丢弃并回写：
        它们对应的 Chrome 进程早已随上个进程退出，Cookie 也已失效，继续保留只会让
        文件与内存/浏览器实际状态长期不一致。
        """
        if not self._persist_file or not os.path.exists(self._persist_file):
            return
        try:
            with open(self._persist_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            records = data.get("sessions", [])
            now = time.time()
            kept = 0
            for rec in records:
                sid = rec.get("id")
                if not sid or self._record_expired(rec, now):
                    continue
                self._recovered[sid] = rec
                kept += 1
            logger.info(f"[SessionManager] 加载持久化会话注册表: {kept} 条（丢弃 {len(records) - kept} 条过期记录）")
            if kept != len(records):
                self._save_persisted()  # 裁剪过期记录后回写
        except Exception as e:
            logger.warning(f"[SessionManager] 加载持久化注册表失败: {e}")

    def _record_expired(self, rec: Dict[str, Any], now: float, max_age: Optional[int] = None) -> bool:
        """判断一条持久化记录是否已过期（无时间戳的历史记录按过期处理）。"""
        created = rec.get("created_at_ts")
        updated = rec.get("updated_at")
        if created is None and updated is None:
            return True
        age_limit = self._session_max_age if max_age is None else max_age
        max_age = age_limit if age_limit > 0 else RECOVERED_TTL_SECONDS
        if created is not None and now - float(created) > max_age:
            return True
        if updated is not None and now - float(updated) > max_age:
            return True
        return False

    def _prune_recovered_locked(self, now: Optional[float] = None, max_age: Optional[int] = None) -> int:
        """删除 _recovered 中的过期记录（调用方持有锁），返回删除数量。"""
        if not self._recovered:
            return 0
        moment = time.time() if now is None else now
        stale = [sid for sid, rec in self._recovered.items() if self._record_expired(rec, moment, max_age)]
        for sid in stale:
            self._recovered.pop(sid, None)
        if stale:
            logger.info(f"[SessionManager] 清理 {len(stale)} 条过期遗留会话记录: {', '.join(stale)}")
        return len(stale)

    def _save_persisted(self) -> None:
        """将当前会话配置（含 Cookie 域）写入持久化文件。"""
        if not self._persist_file:
            return
        with self._lock:
            self._save_persisted_locked()

    def _save_persisted_locked(self) -> None:
        path = self._persist_file
        if not path:
            return
        self._prune_recovered_locked()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            recs: List[Dict[str, Any]] = []
            for rec in self._recovered.values():
                recs.append(rec)
            for s in self._sessions.values():
                d = s.to_dict()
                d["updated_at"] = time.time()
                recs.append(d)
            # 去重（以 id 为准）
            by_id: Dict[str, Dict[str, Any]] = {r["id"]: r for r in recs}
            tmp = f"{path}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"sessions": list(by_id.values())}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
        except Exception as e:
            logger.debug(f"[SessionManager] 持久化失败: {e}")

    def recovered_sessions(self) -> List[Dict[str, Any]]:
        """上次进程遗留、尚未重新创建的会话记录。"""
        with self._lock:
            return list(self._recovered.values())

    def forget_recovered(self, session_id: str) -> None:
        with self._lock:
            self._recovered.pop(session_id, None)
            self._save_persisted()

    def clear_recovered(self) -> int:
        """清空全部遗留会话记录，返回清除数量。"""
        with self._lock:
            n = len(self._recovered)
            self._recovered.clear()
            self._save_persisted()
            return n

    # ---------- 会话生命周期 ----------

    def create(
        self,
        session_id: str,
        fingerprint_profile: Optional[str],
        user_agent: Optional[str],
        proxy: Optional[str],
        browser: Chromium,
        fp_profile_id: Optional[str] = None,
        fp_env: Optional[Dict[str, str]] = None,
        instance_key: Optional[str] = None,
        requested_user_agent: Optional[str] = None,
        requested_fp_profile_id: Optional[str] = None,
    ) -> Session:
        """创建会话。

        browser 已由服务层绑定到对应指纹实例（core 不感知 fp 层）。
        fp_env 为解析后的指纹环境变量（用于网络层 UA 头一致性）。
        instance_key 为该会话使用的浏览器实例 key（用于释放时回收）。
        """
        victim: Optional[str] = None
        with self._lock:
            if session_id in self._sessions:
                raise ValueError(f"会话 '{session_id}' 已存在")
            if len(self._sessions) >= self._max_sessions:
                idle = [s for s in self._sessions.values() if not s.is_active]
                if idle:
                    victim = min(idle, key=lambda s: s.last_used_at).id
                else:
                    logger.warning(f"会话数量达到上限 {self._max_sessions}，所有会话都在使用中，暂不驱逐")
        if victim:
            # 关闭旧会话可能阻塞，放到锁外执行
            logger.warning(f"会话数量达到上限 {self._max_sessions}，移除最旧空闲会话 {victim}")
            try:
                self.delete(victim)
            except ValueError:
                pass
        with self._lock:
            if session_id in self._sessions:
                raise ValueError(f"会话 '{session_id}' 已存在")
            fingerprint = FingerprintManager(fingerprint_profile)
            session = Session(
                session_id=session_id,
                browser=browser,
                fingerprint=fingerprint,
                user_agent=user_agent,
                proxy=proxy,
                fp_profile_id=fp_profile_id,
                fp_env=fp_env,
                requested_user_agent=requested_user_agent,
                requested_fp_profile_id=requested_fp_profile_id,
            )
            session.instance_key = instance_key
            self._sessions[session_id] = session
            self._recovered.pop(session_id, None)
            self._save_persisted()
        publish_event("session_created", {"id": session_id, "fp_profile_id": fp_profile_id})
        return session

    def get(self, session_id: str) -> Session:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise ValueError(f"会话 '{session_id}' 未找到")
            session.touch()
            return session

    def list_all(self) -> List[Dict[str, Any]]:
        with self._lock:
            sessions = list(self._sessions.values())
        return [s.to_dict() for s in sessions]

    def delete(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
            if session is None:
                raise ValueError(f"会话 '{session_id}' 未找到")
        # 关闭可能在 DrissionPage 侧阻塞（messenger/frame 异常），不能持管理器锁执行，
        # 否则会卡死所有会话 API 与清理循环。
        # 会话一旦从注册表移除，就必须完成持久化删除；关闭失败（detached frame/
        # _stop_messenger TypeError）不能阻断删除，否则文件与内存永久不一致。
        try:
            session.close()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[SessionManager] 关闭会话 {session_id} 时出错（已继续删除）: {e}")
        # 释放浏览器实例引用（无其他会话使用时回收实例，释放内存）
        if session.instance_key and self._pool is not None:
            try:
                self._pool.release(session.instance_key)
            except Exception as e:
                logger.debug(f"[SessionManager] 释放实例引用失败: {e}")
        with self._lock:
            self._save_persisted()
        publish_event("session_deleted", {"id": session_id})

    def delete_all(self) -> None:
        with self._lock:
            ids = list(self._sessions.keys())
        for sid in ids:
            try:
                self.delete(sid)
            except ValueError:
                continue

    def delete_expired(
        self,
        max_idle_seconds: Optional[int] = None,
        max_age_seconds: Optional[int] = None,
    ) -> int:
        """清理过期会话（内存 + 持久化文件），返回清理数量。

        规则：
        - 未在执行的会话，空闲超过 session TTL → 删除；
        - 存活超过 max age 且未在执行 → 删除；
        - 超过 op_timeout 仍“在执行”的操作视为线程卡死，先回收 active_ops；
        - 持久化注册表里的遗留记录超过 max age → 从内存与文件同时删除。
        """
        threshold = max_idle_seconds if max_idle_seconds is not None else self._session_ttl
        max_age = max_age_seconds if max_age_seconds is not None else self._session_max_age
        now = time.monotonic()
        with self._lock:
            # 先回收卡死操作，否则脏 active_ops 会让会话永远“活跃”、无法清理。
            for session in list(self._sessions.values()):
                session.release_stale_operations(self._op_timeout)

            expired = [
                sid
                for sid, session in self._sessions.items()
                if (
                    (not session.is_active and now - session.last_used_at > threshold)
                    or (max_age > 0 and now - session.created_at > max_age)
                )
            ]
            pruned = self._prune_recovered_locked(max_age=max_age)
            if pruned:
                self._save_persisted()
        # 关闭会话放锁外执行：个别 tab 关闭可能阻塞，不能卡住管理器与 API。
        removed = 0
        for sid in expired:
            if sid not in self._sessions:
                continue
            logger.warning(f"[SessionManager] 强制清理会话 {sid}（空闲超时或存活超时）")
            try:
                self.delete(sid)
                removed += 1
            except Exception as e:  # noqa: BLE001 - 单个会话失败不能中断整轮清理
                logger.warning(f"[SessionManager] 清理会话 {sid} 失败: {e}")
        return removed + pruned
