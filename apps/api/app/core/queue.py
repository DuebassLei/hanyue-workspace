"""任务队列（设计 §5.8 / §11.1）：Redis 优先，本地线程池兜底。

- 生产：配置 `REDIS_URL`，API 只写任务 + RPUSH，Worker 进程 BLPOP 消费。
- 开发：没有 Redis 时用进程内线程池真实执行，任务状态照样落库。
- 断线恢复：`recover_pending()` 只补投「启动前创建且尚未投递」的任务；
  `recover_stale_running()` 回收执行中进程崩溃遗留的 running 任务。
  两者配合 `run_job` 的原子领取（CAS），保证不会重复执行同一任务。
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from .. import models
from .db import SessionLocal
from .logging import get_logger

QUEUE_KEY = "hanyue:jobs"
_DEDUPE_PREFIX = "hanyue:job:pending:"
_DEDUPE_TTL = 24 * 3600
MAX_ATTEMPTS = 3
# 进程启动瞬间：本进程内 enqueue 的任务 created_at 一定晚于它，恢复时自动排除
BOOT_TIME = datetime.now(timezone.utc)

logger = get_logger("app.queue")
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="hanyue-job")
# 进程内在跑去重：线程池模式没有 Redis SETNX，重复 dispatch（恢复 + 接力撞车）
# 会把同一 job 投两次。CAS 领取能保证只执行一次，但白占一个工作线程，这里直接挡掉。
_INFLIGHT: set[str] = set()
_INFLIGHT_LOCK = threading.Lock()


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite 会把带时区的 datetime 读回 naive，比较前统一补 UTC。"""
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# 批量生图任务的执行租约。租约起点是领取时刻（started_at），由 worker 心跳
# （刷新 updated_at）续约；没有心跳就到期，到期只给所有者「确认终止」的权限，
# 不触发自动回收，也不重放供应商请求。
BATCH_LEASE_EXPIRED_CODE = "lease_expired"
_BATCH_JOB_NOT_FOUND = "not_found"
_BATCH_JOB_NOT_BATCH = "not_batch"
_BATCH_JOB_NOT_RUNNING = "not_running"
_BATCH_JOB_LEASE_ACTIVE = "lease_active"
_BATCH_JOB_FENCED = "conflict"
_BATCH_JOB_FAILED = "failed"


def is_batch_image_job(job: models.BackgroundJob) -> bool:
    """只有实验性生图工作台的批量成员才走租约终止语义。"""
    return job.queue == "ai-image" and bool(
        (job.payload or {}).get("studioSnapshot", {}).get("batchId")
    )


def batch_lease_expires_at(
    job: models.BackgroundJob, *, lease_seconds: int | None = None
) -> datetime | None:
    """批量任务的租约截止时间；非批量任务或尚未领取时返回 None。

    起点取领取时刻与最近一次心跳（`updated_at`）中较晚者：worker 还活着就会
    持续续约，进程崩溃后心跳停止，租约按最后一个心跳自然到期。
    """
    if not is_batch_image_job(job):
        return None
    started = _as_utc(job.started_at)
    if started is None:
        return None
    heartbeat = _as_utc(job.updated_at)
    base = max(started, heartbeat) if heartbeat is not None else started
    if lease_seconds is None:
        from .config import get_settings

        lease_seconds = get_settings().job_lease_seconds
    return base + timedelta(seconds=max(1, int(lease_seconds)))


def batch_lease_expired(
    job: models.BackgroundJob,
    *,
    lease_seconds: int | None = None,
    now: datetime | None = None,
) -> bool:
    """租约是否已经过期。缺少 started_at 的任务无法证明租约，视为未过期。"""
    expires_at = batch_lease_expires_at(job, lease_seconds=lease_seconds)
    if expires_at is None:
        return False
    current = _as_utc(now) or datetime.now(timezone.utc)
    return current >= expires_at


def mark_batch_job_failed_if_lease_expired(
    db,
    job_id: str,
    *,
    owner_user_id: str,
    lease_seconds: int | None = None,
) -> str:
    """所有者在租约到期后手工终止卡住的批量任务。

    CAS 条件（status=running 且 started_at 未变）同时充当栅栏：真的在跑的
    worker 仍持有同一份 started_at，但状态已被改成 failed 后会自行放弃；
    这里绝不 requeue、不重放、不调用供应商。
    返回值：failed / lease_active / not_running / not_batch / not_found / conflict。
    """
    job = db.scalars(
        select(models.BackgroundJob)
        .where(models.BackgroundJob.id == job_id)
        .with_for_update()
    ).first()
    if job is None or job.owner_user_id != owner_user_id:
        return _BATCH_JOB_NOT_FOUND
    if not is_batch_image_job(job):
        return _BATCH_JOB_NOT_BATCH
    if job.status != "running":
        return _BATCH_JOB_NOT_RUNNING
    if not batch_lease_expired(job, lease_seconds=lease_seconds):
        return _BATCH_JOB_LEASE_ACTIVE

    changed = db.execute(
        update(models.BackgroundJob)
        .where(
            models.BackgroundJob.id == job.id,
            models.BackgroundJob.owner_user_id == owner_user_id,
            models.BackgroundJob.status == "running",
            models.BackgroundJob.started_at == job.started_at,
            # 读到的 updated_at 与写入时必须一致：若 worker 恰好在两次查询之间
            # 心跳续约，CAS 失败并让所有者重试，绝不误杀仍在执行的任务。
            models.BackgroundJob.updated_at == job.updated_at,
        )
        .values(
            status="failed",
            error_code=BATCH_LEASE_EXPIRED_CODE,
            error_message="任务租约已过期，所有者已确认终止；供应商结果请人工核实",
            completed_at=datetime.now(timezone.utc),
        )
    ).rowcount
    db.commit()
    return _BATCH_JOB_FAILED if changed == 1 else _BATCH_JOB_FENCED


def heartbeat_batch_job(job_id: str, *, started_at=None) -> bool:
    """刷新运行中批量任务的 updated_at，作为执行租约心跳。

    只有仍持有同一 `started_at` 且状态为 running 的 worker 能续约；返回 False
    表示任务已被终止、已被其他执行者领取或已结束，调用方应停止心跳。
    心跳写入失败（如数据库短暂锁竞争）由调用方记录并继续，绝不把任务判失败。
    """
    with SessionLocal() as db:
        stmt = update(models.BackgroundJob).where(
            models.BackgroundJob.id == job_id,
            models.BackgroundJob.status == "running",
        )
        if started_at is not None:
            stmt = stmt.where(models.BackgroundJob.started_at == started_at)
        changed = db.execute(
            stmt.values(updated_at=datetime.now(timezone.utc))
        ).rowcount
        db.commit()
        return changed == 1


_BATCH_DISPATCH_GUARD = threading.Lock()
_BATCH_DISPATCH_LOCKS: dict[str, threading.Lock] = {}


def _batch_dispatch_lock(batch_id: str) -> threading.Lock:
    with _BATCH_DISPATCH_GUARD:
        return _BATCH_DISPATCH_LOCKS.setdefault(batch_id, threading.Lock())


def image_batch_concurrency() -> int:
    from .config import get_settings

    return max(1, int(get_settings().image_batch_concurrency))


def _batch_member_jobs(db, batch_id: str) -> list[models.BackgroundJob]:
    """按提交顺序返回批次成员的任务行；已被删除的成员直接跳过。"""
    batch = db.get(models.ImageStudioBatch, batch_id)
    if batch is None:
        return []
    ids = [
        item.get("jobId")
        for item in (batch.jobs or [])
        if isinstance(item, dict) and item.get("jobId")
    ]
    if not ids:
        return []
    rows = db.scalars(
        select(models.BackgroundJob).where(models.BackgroundJob.id.in_(ids))
    ).all()
    by_id = {row.id: row for row in rows}
    return [by_id[job_id] for job_id in ids if job_id in by_id]


def dispatch_batch_members(
    batch_id: str, *, exclude: set[str] | None = None
) -> list[str]:
    """把批次内排队成员补投到并发上限为止，返回本次实际投递的 jobId。

    空闲槽数 = 批次并发上限 - 活跃成员数。`exclude` 用于排除刚刚落定、正在
    释放自己槽位的那个成员（它还留在进程内在跑集合里，算进去会让批次少补一个）。
    投递在进程内锁下完成，两个并发调用不会重复占用同一个槽位。
    """
    exclude = set(exclude or ())
    with _batch_dispatch_lock(batch_id):
        with SessionLocal() as db:
            members = _batch_member_jobs(db, batch_id)
            if not members:
                return []
            with _INFLIGHT_LOCK:
                # 已落定（成功/失败/取消）的成员即使线程还没完全退出也不再占槽：
                # 所有者手工终止的僵尸任务正是靠这一点把槽位让给下一个成员。
                inflight = {
                    row.id
                    for row in members
                    if row.id in _INFLIGHT and row.status in ("queued", "running")
                }
            active = {row.id for row in members if row.status == "running"} | inflight
            room = image_batch_concurrency() - len(active - exclude)
            if room <= 0:
                return []
            queued = [
                row.id
                for row in members
                if row.status == "queued" and row.id not in inflight and row.id not in exclude
            ][:room]
        dispatched: list[str] = []
        for job_id in queued:
            try:
                if dispatch(job_id, batch=True):
                    dispatched.append(job_id)
            except Exception:  # 单个成员投递失败不影响其余成员，恢复扫描会补投
                logger.exception("批量成员 %s 投递失败，等待恢复扫描", job_id)
        return dispatched


def resume_batch_job(job_id: str) -> None:
    """批量成员落定（成功、失败、取消或失去租约）后补投下一个排队成员。"""
    with SessionLocal() as db:
        job = db.get(models.BackgroundJob, job_id)
        snapshot = (job.payload or {}).get("studioSnapshot") if job else None
        batch_id = (snapshot or {}).get("batchId")
    if batch_id:
        dispatch_batch_members(batch_id, exclude={job_id})


def backend_name() -> str:
    try:
        import redis  # noqa: F401
    except ImportError:
        return "threadpool"
    return "redis" if os.getenv("REDIS_URL", "").strip() else "threadpool"


def _redis_client():
    import redis

    return redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


def create_job(
    db,
    *,
    owner_user_id: str,
    queue: str,
    kind: str,
    payload: dict,
) -> models.BackgroundJob:
    """Add a queued job to the caller's transaction without committing or dispatching."""
    job = models.BackgroundJob(
        owner_user_id=owner_user_id,
        queue=queue,
        kind=kind,
        payload=payload,
        status="queued",
    )
    db.add(job)
    db.flush()
    return job


def enqueue(
    db,
    *,
    owner_user_id: str,
    queue: str,
    kind: str,
    payload: dict,
) -> str:
    """Create and dispatch a job; callers must commit related business state first."""
    job = create_job(
        db,
        owner_user_id=owner_user_id,
        queue=queue,
        kind=kind,
        payload=payload,
    )
    db.commit()
    dispatch(job.id)
    return job.id


def dispatch(job_id: str, *, from_recovery: bool = False, batch: bool = False) -> bool:
    """投递一个 jobId；Redis 模式用 SETNX 去重，返回是否真的投递。"""
    if backend_name() == "redis":
        try:
            client = _redis_client()
            # The marker and queue insertion must succeed atomically: otherwise a
            # crash between SET and RPUSH hides a job for the marker's entire TTL.
            return bool(client.eval(
                "if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end "
                "redis.call('RPUSH', KEYS[2], ARGV[1]) "
                "redis.call('SET', KEYS[1], '1', 'EX', ARGV[2]) return 1",
                2, _DEDUPE_PREFIX + job_id, QUEUE_KEY, job_id, 90 if batch else _DEDUPE_TTL,
            ))
        except Exception as exc:  # 配置错误时明确告警并回退，绝不吞掉任务
            logger.warning("Redis 投递失败，回退本地线程池：%s", exc)
    with _INFLIGHT_LOCK:
        if job_id in _INFLIGHT:
            return False
        _INFLIGHT.add(job_id)
    try:
        _POOL.submit(_run, job_id)
    except RuntimeError as exc:  # 线程池已关闭（测试/进程退出）
        with _INFLIGHT_LOCK:
            _INFLIGHT.discard(job_id)
        logger.warning("线程池拒绝任务 %s：%s", job_id, exc)
        return False
    return True


def mark_dispatched_done(job_id: str) -> None:
    """任务被原子领取后清除去重标记，之后若崩溃仍可由恢复逻辑补投。"""
    if backend_name() != "redis":
        return
    try:
        _redis_client().delete(_DEDUPE_PREFIX + job_id)
    except Exception as exc:
        logger.warning("清除投递标记失败（不影响执行）：%s", exc)


def _run(job_id: str) -> None:
    from ..services import job_runner

    try:
        job_runner.run_job(job_id)
    except Exception as exc:  # 兜底：线程异常也不能让任务永远停在 queued
        logger.exception("任务 %s 执行器异常", job_id)
        job_runner.mark_failed(job_id, "internal_error", str(exc))
    finally:
        with _INFLIGHT_LOCK:
            _INFLIGHT.discard(job_id)


# 同组串行：一个贴图集的多张图共享风格参考与供应商配额，并发打过去只会撞 429。
# 做法：同 stickerChainKey 的任务只投递第一个，其余等前序落定后由
# chain_next_if_done 接力投递（CAS 领取保证多消费者下也不重复执行）；跨集合照常并行。
_STICKER_CHAIN_KEY = "stickerChainKey"


def enqueue_chain(db, *, owner_user_id: str, queue: str, kind: str, payloads: list[dict]) -> list[str]:
    """把一组任务按序落库（不立即投递）；调用方给每个 payload 带上同一 stickerChainKey。

    首单由执行器侧的 chain_next_if_done 语义自然起头：这里先投第一单。
    """
    job_ids: list[str] = []
    for item in payloads:
        job = models.BackgroundJob(
            owner_user_id=owner_user_id,
            queue=queue,
            kind=kind,
            payload=item,
            status="queued",
        )
        db.add(job)
        db.flush()
        job_ids.append(job.id)
    db.commit()
    if job_ids:
        dispatch(job_ids[0])
    return job_ids


def _chain_members(db, group_key: str, *, owner_user_id: str | None = None):
    """取同链未落定的成员（queued/running），按创建顺序。

    payload 是 JSON 列，链键只能回 Python 侧比对；用 owner 谓词把扫描面收窄到
    单个用户的 ai-image 任务，避免一个用户的重试去翻全库。
    """
    stmt = select(models.BackgroundJob).where(
        models.BackgroundJob.queue == "ai-image",
        models.BackgroundJob.status.in_(("queued", "running")),
    )
    if owner_user_id:
        stmt = stmt.where(models.BackgroundJob.owner_user_id == owner_user_id)
    rows = db.scalars(stmt.order_by(models.BackgroundJob.created_at, models.BackgroundJob.id)).all()
    return [row for row in rows if (row.payload or {}).get(_STICKER_CHAIN_KEY) == group_key]


def chain_next_if_done(payload: dict, *, owner_user_id: str | None = None) -> None:
    """任务落定后由执行器回调：同链若没有 running 成员，投递最早的 queued 成员。"""
    group_key = (payload or {}).get(_STICKER_CHAIN_KEY)
    if not group_key:
        return
    db = SessionLocal()
    try:
        members = _chain_members(db, group_key, owner_user_id=owner_user_id)
        if any(row.status == "running" for row in members):
            return
        nxt = next((row for row in members if row.status == "queued"), None)
        if nxt is not None:
            dispatch(nxt.id)
    finally:
        db.close()


def chain_busy(db, *, owner_user_id: str, group_key: str) -> bool:
    """该链是否还有未落定成员（queued 或 running）——调用方据此拒绝新一批任务。

    返回「链上是否还有成员」而不是「本次是否真投出去」：调用方要据此拒绝新任务，
    若按投递结果判断，去重生效（已投递/在途）时反而会放行，让新旧两批并存，
    串行链就退化成两条交错链。
    顺带自愈：只剩排队、没人跑（接力断掉或重启后没补投）时把链头补投起来。
    """
    members = _chain_members(db, group_key, owner_user_id=owner_user_id)
    if not members:
        return False
    queued = [row for row in members if row.status == "queued"]
    if queued and not any(row.status == "running" for row in members):
        # from_recovery=True：Redis 路径靠 SETNX 标记去重，避免重复 rpush
        dispatch(queued[0].id, from_recovery=True)
    return True


_RECOVERY_STOP = None
_RECOVERY_THREAD = None
_RECOVERY_LOCK = threading.Lock()


def start_batch_recovery() -> None:
    """Periodically recover committed batch and sticker jobs awaiting dispatch."""
    global _RECOVERY_THREAD, _RECOVERY_STOP
    with _RECOVERY_LOCK:
        if _RECOVERY_THREAD and _RECOVERY_THREAD.is_alive():
            return
        stop = threading.Event()
        _RECOVERY_STOP = stop
        def loop():
            while not stop.wait(30):
                for scan in (recover_batch_pending, recover_sticker_pending):
                    try:
                        scan()
                    except Exception:
                        logger.exception("Image recovery scan %s failed", scan.__name__)
        _RECOVERY_THREAD = threading.Thread(target=loop, name="image-batch-recovery", daemon=True)
        _RECOVERY_THREAD.start()


def stop_batch_recovery() -> None:
    global _RECOVERY_THREAD, _RECOVERY_STOP
    with _RECOVERY_LOCK:
        if _RECOVERY_STOP:
            _RECOVERY_STOP.set()
        if _RECOVERY_THREAD:
            _RECOVERY_THREAD.join(timeout=5)
            if not _RECOVERY_THREAD.is_alive():
                _RECOVERY_THREAD = None
                _RECOVERY_STOP = None


def recover_batch_pending() -> int:
    db = SessionLocal()
    try:
        rows = db.scalars(select(models.BackgroundJob).where(
            models.BackgroundJob.status == "queued", models.BackgroundJob.started_at.is_(None),
            models.BackgroundJob.kind == "image-generation",
        )).all()
        cutoff = datetime.now(timezone.utc).timestamp() - 60
        batch_ids = {
            (row.payload or {}).get("studioSnapshot", {}).get("batchId")
            for row in rows
            if (row.payload or {}).get("studioSnapshot", {}).get("batchId")
            and _as_utc(row.created_at).timestamp() < cutoff
        }
    finally:
        db.close()
    # 每个批次按并发上限补投，而不是把所有排队成员一次性重投打回全并发。
    return sum(len(dispatch_batch_members(batch_id)) for batch_id in batch_ids)


def recover_sticker_pending() -> int:
    """Retry old queued sticker jobs, selecting only the first member of each chain."""
    cutoff = datetime.now(timezone.utc).timestamp() - 60
    with SessionLocal() as db:
        rows = db.scalars(select(models.BackgroundJob).where(
            models.BackgroundJob.queue == "ai-image",
            models.BackgroundJob.status.in_(("queued", "running")),
        ).order_by(models.BackgroundJob.created_at, models.BackgroundJob.id)).all()
        chains = {}
        running = set()
        singles = []
        for row in rows:
            payload = row.payload or {}
            if not payload.get("stickerImageId"):
                continue
            key = payload.get(_STICKER_CHAIN_KEY)
            if key:
                if row.status == "running":
                    running.add(key)
                elif row.started_at is None:
                    chains.setdefault(key, row)
            elif row.status == "queued" and row.started_at is None:
                singles.append(row)
        eligible = singles + [row for key, row in chains.items() if key not in running]
        ids = [row.id for row in eligible if _as_utc(row.created_at).timestamp() < cutoff]
    return sum(1 for job_id in ids if _recover_sticker_dispatch(job_id))


def _recover_sticker_dispatch(job_id: str) -> bool:
    # BLPOP can remove the list item before the worker claims it in the DB.
    # Atomically restore a missing item even if its old dedupe marker survives.
    # A worker racing this scan still has to win the queued -> running CAS.
    if backend_name() == "redis":
        try:
            return bool(_redis_client().eval(
                "if redis.call('LPOS', KEYS[2], ARGV[1]) then return 0 end "
                "redis.call('RPUSH', KEYS[2], ARGV[1]) "
                "redis.call('SET', KEYS[1], '1', 'EX', ARGV[2]) return 1",
                2, _DEDUPE_PREFIX + job_id, QUEUE_KEY, job_id, _DEDUPE_TTL,
            ))
        except Exception:
            logger.exception("Sticker recovery Redis scan failed for %s", job_id)
            return False
    return dispatch(job_id, from_recovery=True)


def recover_pending() -> int:
    """重投「已入队但尚未开始」的任务（断线恢复，设计 §6.6）。

    线程池模式处理启动前的任务和超过宽限期的批次任务；贴图任务另有周期扫描。
    Redis 模式由 SETNX 去重键保证不重复 rpush。
    贴图链成员不在这里全量补投——每链只投最早的一单，其余靠链式接力，
    否则重启会把一条串行链打回并发。
    """
    db = SessionLocal()
    try:
        rows = db.scalars(
            select(models.BackgroundJob).where(
                models.BackgroundJob.status == "queued",
                models.BackgroundJob.started_at.is_(None),
            )
        ).all()
        if backend_name() == "threadpool":
            # Batch jobs may be committed but never dispatched if the process survives
            # a dispatch failure. Retry them after a grace period; _INFLIGHT dedupes.
            cutoff = datetime.now(timezone.utc).timestamp() - 60
            rows = [row for row in rows if _as_utc(row.created_at) < BOOT_TIME or (
                (row.payload or {}).get("studioSnapshot", {}).get("batchId")
                and _as_utc(row.created_at).timestamp() < cutoff
            )]
        batch_ids = {
            (row.payload or {}).get("studioSnapshot", {}).get("batchId")
            for row in rows
            if (row.payload or {}).get("studioSnapshot", {}).get("batchId")
        }
        plain_ids = [
            row.id
            for row in rows
            if not (row.payload or {}).get(_STICKER_CHAIN_KEY)
            and (row.payload or {}).get("studioSnapshot", {}).get("batchId") is None
        ]
        chain_first: dict[str, str] = {}
        chain_has_running: set[str] = set()
        chain_rows = db.scalars(
            select(models.BackgroundJob)
            .where(
                models.BackgroundJob.queue == "ai-image",
                models.BackgroundJob.status.in_(("queued", "running")),
            )
            .order_by(models.BackgroundJob.created_at, models.BackgroundJob.id)
        ).all()
        for row in chain_rows:
            key = (row.payload or {}).get(_STICKER_CHAIN_KEY)
            if not key:
                continue
            if row.status == "running":
                chain_has_running.add(key)
            else:
                chain_first.setdefault(key, row.id)
        ids = plain_ids + [jid for key, jid in chain_first.items() if key not in chain_has_running]
    finally:
        db.close()
    total = sum(1 for job_id in ids if dispatch(job_id, from_recovery=True))
    # 批次成员按批次并发上限补投，而不是一次把整批重投。
    for batch_id in batch_ids:
        total += len(dispatch_batch_members(batch_id))
    return total


def recover_stale_running(lease_seconds: int | None = None) -> int:
    """回收执行中进程崩溃遗留的 running 任务。

    普通任务超过租约后重试或标记失败。贴图及生图批次供应商调用的结果未知，
    不自动重放或改变 running 状态；须由操作人员核实。
    started_at 仅在部分任务阶段刷新，不能作为所有供应商调用的可靠判活。
    """
    from .config import get_settings

    settings = get_settings()
    default_lease = lease_seconds or settings.job_lease_seconds
    now = datetime.now(timezone.utc).timestamp()
    db = SessionLocal()
    stale: list[str] = []
    try:
        rows = db.scalars(
            select(models.BackgroundJob).where(models.BackgroundJob.status == "running")
        ).all()
        for row in rows:
            if row.kind.startswith("user-script."):
                cutoff = now - max(
                    default_lease,
                    int((row.payload or {}).get("scriptTimeoutSeconds") or 0) + 30,
                )
            else:
                cutoff = now - default_lease
            started = _as_utc(row.started_at)
            if started is None or started.timestamp() > cutoff:
                continue
            if ((row.payload or {}).get("studioSnapshot", {}).get("batchId")
                    or (row.payload or {}).get("stickerImageId")):
                # No reliable lease heartbeat/fencing exists for provider calls.
                # A slow live worker and a dead worker are indistinguishable: leave
                # it running for operator reconciliation, never replay or invalidate.
                continue
            if row.kind == "wechat_draft":
                # A crashed draft/add may already exist remotely; replay is unsafe.
                changed = db.execute(update(models.BackgroundJob).where(
                    models.BackgroundJob.id == row.id,
                    models.BackgroundJob.status == "running",
                    models.BackgroundJob.started_at == row.started_at,
                ).values(status="failed", error_code="draft_result_unknown",
                         error_message="执行进程中断，请核实公众号草稿箱结果后处理",
                         completed_at=datetime.now(timezone.utc))).rowcount
                if changed == 1:
                    from ..services import publish_state
                    pub = db.get(models.PublishJob, (row.payload or {}).get("publishJobId"))
                    if pub and pub.status not in publish_state.TERMINAL:
                        pub.error_code = "draft_result_unknown"
                        pub.error_message = "执行进程中断，请核实公众号草稿箱结果后处理"
                        publish_state.apply_transition(pub, publish_state.NEEDS_ATTENTION,
                                                       note=pub.error_message)
                continue
            if (row.attempt_count or 0) >= MAX_ATTEMPTS:
                db.execute(
                    update(models.BackgroundJob)
                    .where(
                        models.BackgroundJob.id == row.id,
                        models.BackgroundJob.status == "running",
                    )
                    .values(
                        status="failed",
                        error_code="worker_crashed",
                        error_message="任务执行进程中断且已达最大重试次数",
                        completed_at=datetime.now(timezone.utc),
                    )
                )
            else:
                changed = db.execute(
                    update(models.BackgroundJob)
                    .where(
                        models.BackgroundJob.id == row.id,
                        models.BackgroundJob.status == "running",
                    )
                    .values(status="queued", started_at=None, progress=0)
                )
                if changed.rowcount == 1:
                    stale.append(row.id)
        db.commit()
    finally:
        db.close()
    # 不在这里单独投递，交给调用方紧随其后的 recover_pending()，避免双重入队
    return len(stale)
