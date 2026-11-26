"""异步任务执行器：把 queued 任务真实推进到终态（设计 §6.6 / §11.1）。

所有失败都带明确 errorCode，外部能力缺失时绝不写入 0 或占位数据。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import or_, select, update

from .. import models
from ..connectors import registry
from ..connectors.wechat_mp import WeChatMPConnector, WeChatMPError
from ..core import queue
from ..core.config import get_settings
from ..core.db import SessionLocal
from ..core.deps import default_workspace
from ..core.security import decrypt_secret, sign_asset_url
from . import handdraw, image_provider, image_service, publish_state, wechat_article
from . import scheduled_tasks

RETRYABLE_CODES = {"provider_unreachable", "provider_error", "provider_timeout", "rate_limited"}
MAX_ATTEMPTS = queue.MAX_ATTEMPTS
logger = logging.getLogger(__name__)


class JobFailure(RuntimeError):
    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class LeaseLost(RuntimeError):
    """批量任务的执行栅栏已失效：所有者终止或任务被别的执行者接管。"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _batch_lease_lost(job: models.BackgroundJob) -> bool:
    """批量任务的栅栏 = 状态仍为 running 且领取时的 started_at 未被替换。

    租约到期本身不在这里判死；只有所有者显式终止（状态变更）或任务被重新
    领取（started_at 变更）才视为失去租约。这样慢但活着的 worker 不会仅因
    超过 lease_seconds 就丢弃已经付费的供应商结果。
    """
    if not queue.is_batch_image_job(job):
        return False
    session = SessionLocal()
    try:
        row = session.get(models.BackgroundJob, job.id)
    finally:
        session.close()
    if (
        row is None
        or row.status != "running"
        or row.started_at is None
        or job.started_at is None
    ):
        return True
    return _as_utc(row.started_at) != _as_utc(job.started_at)


def _ensure_batch_lease(job: models.BackgroundJob) -> None:
    if _batch_lease_lost(job):
        raise LeaseLost(f"任务 {job.id} 的执行租约已失效")


def _assert_batch_lease_for_write(db, job: models.BackgroundJob) -> None:
    """在同一个事务里用条件 UPDATE 做原子栅栏。

    独立会话的读检查存在检查与写入之间的窗口；这里让数据库在写入前确认
    「仍是 running 且 started_at 未变」，并发终止因此只能二选一。
    """
    if not queue.is_batch_image_job(job):
        return
    if job.started_at is None:
        raise LeaseLost(f"任务 {job.id} 缺少领取时刻")
    changed = db.execute(
        update(models.BackgroundJob)
        .where(
            models.BackgroundJob.id == job.id,
            models.BackgroundJob.status == "running",
            models.BackgroundJob.started_at == job.started_at,
        )
        .values(updated_at=_utcnow())
    ).rowcount
    if changed != 1:
        raise LeaseLost(f"任务 {job.id} 的执行租约已失效")


def _ext(mime: str) -> str:
    return {
        "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
        "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/wav": ".wav",
        "video/mp4": ".mp4",
    }.get(mime, ".bin")


def _current_status(job_id: str) -> str | None:
    """用独立会话读最新状态，用于协作式取消，不干扰当前执行会话。"""
    session = SessionLocal()
    try:
        row = session.get(models.BackgroundJob, job_id)
        return row.status if row else None
    finally:
        session.close()


def _write_terminal(
    db, job_id: str, *, fence_started_at: datetime | None = None, **values
) -> bool:
    """条件写回终态：cancelled 的任务不允许被成功/失败覆盖。

    定时任务的触发账本（scheduled_task_runs）也在这里回写——这是 job 写终态的
    唯一入口，回写放在别处就必然有漏网路径，两处状态就会长期不一致。

    fence_started_at 仅批量任务传入：终态写回还要求领取时的 started_at 未变，
    防止失去租约的旧执行者覆盖新状态。
    """
    # 用列查询而不是 ORM 对象：identity map 里可能还是领取时的旧值。
    meta = db.execute(
        select(
            models.BackgroundJob.payload,
            models.BackgroundJob.started_at,
        ).where(models.BackgroundJob.id == job_id)
    ).first()
    predicates = [
        models.BackgroundJob.id == job_id,
        models.BackgroundJob.status.notin_(["cancelled", "succeeded", "failed"]),
    ]
    if fence_started_at is not None:
        predicates.append(models.BackgroundJob.started_at == fence_started_at)
    changed = db.execute(
        update(models.BackgroundJob)
        .where(*predicates)
        .values(**values)
    )
    db.commit()
    ok = changed.rowcount == 1
    if ok and meta is not None:
        payload = meta.payload or {}
        if payload.get("scheduledRunId"):
            scheduled_tasks.sync_run_from_job(
                db,
                job_id,
                status=str(values.get("status") or ""),
                error_code=values.get("error_code"),
                error_message=values.get("error_message"),
                started_at=meta.started_at,
                completed_at=values.get("completed_at"),
            )
    return ok


def mark_failed(job_id: str, code: str, message: str) -> None:
    db = SessionLocal()
    try:
        _write_terminal(
            db,
            job_id,
            status="failed",
            error_code=code,
            error_message=message[:1000],
            completed_at=_utcnow(),
        )
    finally:
        db.close()


def _start_batch_heartbeat(job_id: str, started_at) -> tuple[threading.Event, threading.Thread]:
    """批量任务执行期间定期续约租约；任务结束或失去栅栏后自行退出。"""
    interval = max(1.0, float(get_settings().job_lease_seconds) / 3)
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(interval):
            try:
                if not queue.heartbeat_batch_job(job_id, started_at=started_at):
                    logger.info("任务 %s 心跳发现租约已失效，停止续约", job_id)
                    return
            except Exception:  # 数据库短暂锁竞争不应让任务失败
                logger.warning("任务 %s 心跳写入失败，稍后重试", job_id, exc_info=True)

    thread = threading.Thread(target=beat, name=f"job-heartbeat-{job_id[:8]}", daemon=True)
    thread.start()
    return stop, thread


def run_job(job_id: str) -> None:
    db = SessionLocal()
    heartbeat_stop: threading.Event | None = None
    heartbeat_thread: threading.Thread | None = None
    try:
        # 原子领取（CAS）：并发消费者里只有 rowcount==1 的那个能进入执行体，
        # 避免重复发布 / 重复生图入库。
        claimed = db.execute(
            update(models.BackgroundJob)
            .where(
                models.BackgroundJob.id == job_id,
                models.BackgroundJob.status == "queued",
            )
            .values(
                status="running",
                started_at=_utcnow(),
                attempt_count=models.BackgroundJob.attempt_count + 1,
            )
        )
        db.commit()
        if claimed.rowcount != 1:
            return
        queue.mark_dispatched_done(job_id)

        job = db.get(models.BackgroundJob, job_id)
        # 领取后、执行前再核对一次栅栏：所有者可能恰好在 CAS 领取与执行之间终止。
        if _batch_lease_lost(job):
            logger.warning("任务 %s 领取后租约已失效，未开始执行", job_id)
            return
        fence_started_at = job.started_at if queue.is_batch_image_job(job) else None
        if fence_started_at is not None:
            heartbeat_stop, heartbeat_thread = _start_batch_heartbeat(job_id, fence_started_at)
        for attempt in range(job.attempt_count, MAX_ATTEMPTS + 1):
            if _current_status(job_id) == "cancelled":
                # 链成员被取消也要接力：否则同链 queued 成员无人投递，卡到下次重启
                queue.chain_next_if_done(payload_of(db, job_id), owner_user_id=job.owner_user_id)
                return
            try:
                result = _execute(db, job)
                if job.kind == 'novel.continue':
                    queue.chain_next_if_done(payload_of(db, job_id), owner_user_id=job.owner_user_id)
                    return
                if _current_status(job_id) == "cancelled":
                    queue.chain_next_if_done(payload_of(db, job_id), owner_user_id=job.owner_user_id)
                    return
                # 供应商已经返回也不落终态、不写结果：所有权可能已被终止。
                _ensure_batch_lease(job)
                if _write_terminal(
                    db,
                    job_id,
                    fence_started_at=fence_started_at,
                    status="succeeded",
                    progress=100,
                    result=result,
                    completed_at=_utcnow(),
                ):
                    db.refresh(job)
                queue.chain_next_if_done(payload_of(db, job_id), owner_user_id=job.owner_user_id)
                return
            except LeaseLost:
                logger.warning("任务 %s 租约已失效，丢弃本次执行结果", job_id)
                return
            except JobFailure as exc:
                # Paid provider calls may have succeeded despite a timeout.
                # Do not automatically replay batch or sticker image requests.
                payload = job.payload or {}
                unsafe_replay = bool(payload.get("studioSnapshot", {}).get("batchId") or payload.get("stickerImageId"))
                if exc.retryable and not unsafe_replay and attempt < MAX_ATTEMPTS:
                    db.execute(
                        update(models.BackgroundJob)
                        .where(models.BackgroundJob.id == job_id)
                        .values(attempt_count=attempt + 1, progress=min(90, 30 * attempt))
                    )
                    db.commit()
                    time.sleep(0.4 * (2 ** (attempt - 1)))  # 指数退避
                    if _current_status(job_id) == "cancelled":
                        return
                    continue
                if _batch_lease_lost(job):
                    logger.warning("任务 %s 租约已失效，跳过失败终态与关联回写", job_id)
                    return
                _write_terminal(
                    db,
                    job_id,
                    fence_started_at=fence_started_at,
                    status="failed",
                    error_code=exc.code,
                    error_message=exc.message[:1000],
                    completed_at=_utcnow(),
                )
                db.refresh(job)
                _on_failure(db, job)
                queue.chain_next_if_done(payload_of(db, job_id), owner_user_id=job.owner_user_id)
                return
            except Exception as exc:  # 兜底，保证任务不会永远 queued/running
                if _batch_lease_lost(job):
                    logger.warning("任务 %s 租约已失效，跳过异常终态与关联回写", job_id)
                    return
                _write_terminal(
                    db,
                    job_id,
                    fence_started_at=fence_started_at,
                    status="failed",
                    error_code="internal_error",
                    error_message=f"{type(exc).__name__}: {exc}"[:1000],
                    completed_at=_utcnow(),
                )
                db.refresh(job)
                _on_failure(db, job)
                queue.chain_next_if_done(payload_of(db, job_id), owner_user_id=job.owner_user_id)
                return
    finally:
        if heartbeat_stop is not None:
            heartbeat_stop.set()
            if heartbeat_thread is not None:
                heartbeat_thread.join(timeout=2)
        try:
            # 批量成员无论成功、失败、取消还是失去租约，都要释放自己那一个执行槽，
            # 让同批次下一个排队成员开始；否则整批会停在并发上限处无人补投。
            queue.resume_batch_job(job_id)
        except Exception:  # 补投失败由恢复扫描兜底，不影响已落定的任务状态
            logger.warning("任务 %s 落定后补投下一批次成员失败", job_id, exc_info=True)
        db.close()


def payload_of(db, job_id: str) -> dict:
    row = db.get(models.BackgroundJob, job_id)
    return (row.payload or {}) if row else {}


def _on_failure(db, job: models.BackgroundJob) -> None:
    """把关联的旧式任务表（同步任务/发布任务）一并推进到终态，避免状态悬空。"""
    payload = job.payload or {}
    if job.queue == "platform-sync":
        sync_job = db.get(models.PlatformSyncJob, payload.get("syncJobId"))
        if sync_job:
            sync_job.status = "failed"
            sync_job.error_code = job.error_code
            sync_job.started_at = sync_job.started_at or job.started_at
            sync_job.completed_at = job.completed_at
            db.commit()
    if job.queue == "platform-publish":
        publish_job = db.get(models.PublishJob, payload.get("publishJobId"))
        if publish_job:
            publish_job.error_code = job.error_code
            publish_job.error_message = job.error_message
            _advance_publish_job_on_failure(db, publish_job, job.error_code or "")
            db.commit()
    if payload.get("storyboardShotId"):
        _apply_storyboard_failure(db, job)
    if payload.get("characterId"):
        _apply_character_image_failure(db, job)


def _apply_character_image_failure(db, job: models.BackgroundJob) -> None:
    payload = job.payload or {}
    row = db.get(models.Character, payload.get("characterId"))
    if not row or row.owner_user_id != job.owner_user_id:
        return
    pending = [dict(item) for item in (row.pending_images or [])]
    hit = next((item for item in pending if item.get("jobId") == job.id), None)
    if hit is None:
        return
    hit["status"] = "failed"
    hit["error"] = (job.error_message or job.error_code or "生成失败")[:500]
    row.pending_images = pending
    db.commit()


def _advance_publish_job_on_failure(db, publish_job: models.PublishJob, error_code: str) -> None:
    """后台任务彻底失败（重试耗尽）后，把发布任务推进到可解释的终态。

    此前失败只写错误字段、状态悬在 publishing/queued，用户永远看不到失败。
    映射原则（对齐 AGENT.md）：
    - 远端已产生内容 → succeeded（绝不再重发）
    - 明确的致命错误（授权失效/内容被拒）→ failed
    - 超时/网络/限流等结果未知 → needs_attention，等用户核实后回填或重试
    """
    if publish_job.status in publish_state.TERMINAL:
        return
    code = (error_code or "").lower()
    if publish_job.remote_content_id:
        target = publish_state.SUCCEEDED
        note = f"后台执行失败但远端已有内容，视为成功（{code}）"
    elif (publish_job.target == "draft" and code not in {
        "draft_result_unknown", "worker_crashed", "internal_error", "timeout", "network_error",
    }) or code in {"auth_expired", "forbidden", "validation_failed", "content_rejected"}:
        target = publish_state.FAILED
        note = f"执行失败：{code}"
    else:
        target = publish_state.NEEDS_ATTENTION
        note = f"执行结果未知（{code}），请核实后回填或重试"
    if target == publish_job.status:
        publish_state.record_history(publish_job, target, actor="system", note=note)
        return
    try:
        publish_state.apply_transition(publish_job, target, actor="system", note=note)
    except publish_state.TransitionError:
        # 兜底：映射结果与状态机冲突时不吞错误，直接标记需人工核实
        publish_state.apply_transition(
            publish_job, publish_state.NEEDS_ATTENTION, actor="system", note=f"异常流转兜底：{note}"
        )


def _handle_user_script(db, job: models.BackgroundJob) -> dict:
    """UI 维护脚本执行：只跑投递时锁定的发布快照，统一走进程内脚本通道。

    与用户脚本同契约 run(params, ctx) -> dict、同一 ScriptContext；执行的是
    用户在界面发布并按版本快照固定的代码。
    """
    from . import script_runtime

    payload = job.payload or {}
    script_id = str(payload.get("scriptId") or "")
    script = db.get(models.ScheduledScript, script_id)
    if script is None:
        raise JobFailure("script_not_found", "脚本不存在或已被删除")
    if script.owner_user_id != job.owner_user_id:
        raise JobFailure("script_not_found", "脚本不存在或无权访问")

    # 快照优先：排队期间脚本被改/停用/重新发布，都不影响已入队的这一次执行。
    # 旧 payload（升级前投递的）没有快照字段，回退读当前发布版。
    snapshot_version = payload.get("scriptVersion")
    if snapshot_version is not None:
        version = db.scalar(
            select(models.ScheduledScriptVersion).where(
                models.ScheduledScriptVersion.script_id == script_id,
                models.ScheduledScriptVersion.version == int(snapshot_version),
            )
        )
        if version is None:
            raise JobFailure(
                "script_snapshot_missing",
                f"执行快照（v{snapshot_version}）缺失，可能已被清理",
            )
        published_code = version.code
        timeout_seconds = int(payload.get("scriptTimeoutSeconds") or script.timeout_seconds)
        # 快照路径不做 enabled 检查：投递时准入已校验，停用只影响之后的触发。
    else:
        if not script.enabled:
            raise JobFailure("script_disabled", "脚本已停用")
        published_code = script.published_code or ""
        timeout_seconds = script.timeout_seconds
    if not published_code:
        raise JobFailure("script_not_published", "脚本尚未发布")

    raw_params = payload.get("scriptParams")
    params = raw_params if isinstance(raw_params, dict) else {}
    user = db.get(models.User, job.owner_user_id)
    if user is None:
        raise JobFailure("owner_missing", "定时任务所属的用户已不存在")

    context = {
        "scriptId": script.id,
        "scriptName": script.name,
        "userId": user.id,
        "scheduledTaskId": str(payload.get("scheduledTaskId") or ""),
        "scheduledRunId": str(payload.get("scheduledRunId") or ""),
        "jobId": job.id,
        "taskType": job.kind,
    }
    try:
        output = script_runtime.run_script(
            code=published_code,
            params=params,
            context=context,
            timeout_seconds=timeout_seconds,
            owner_user_id=job.owner_user_id,
            task_id=str(payload.get("scheduledTaskId") or ""),
            run_id=str(payload.get("scheduledRunId") or ""),
            job_id=job.id,
            task_type=job.kind,
        )
    except script_runtime.ScriptExecutionError as exc:
        raise JobFailure(exc.code, exc.message, retryable=exc.retryable) from exc
    except script_runtime.ScriptValidationError as exc:
        raise JobFailure(exc.code, exc.message, retryable=False) from exc

    result = output["result"]
    summary = str(result.get("summary") or "脚本执行完成")[:300]
    return {
        **result,
        "summary": summary,
        "stdout": output["stdout"],
        "stderr": output["stderr"],
        "scriptId": script.id,
        "scriptVersion": snapshot_version,
    }


def _execute(db, job: models.BackgroundJob) -> dict:
    handler = QUEUE_HANDLERS.get(job.queue)
    if not handler:
        raise JobFailure("unknown_queue", f"未注册的任务队列：{job.queue}")
    return handler(db, job)


def _store_asset(db, user, workspace_id: str, raw: bytes, mime: str, name: str, **extra) -> models.Asset:
    settings = get_settings()
    key = f"{user.id}/{uuid.uuid4().hex}{_ext(mime)}"
    path = image_service.storage_path(settings.storage_dir, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    width = height = None
    if mime.startswith("image/"):
        # PIL 只校验图片；音频/视频素材不做内容校验
        from PIL import Image
        import io

        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
    asset = models.Asset(
        owner_user_id=user.id,
        workspace_id=workspace_id,
        storage_key=key,
        original_name=name,
        mime_type=mime,
        size_bytes=len(raw),
        width=width,
        height=height,
        checksum=hashlib.sha256(raw).hexdigest(),
        **extra,
    )
    db.add(asset)
    db.flush()
    return asset


def _fill_late_anchor_reference(db, payload: dict) -> dict:
    """入队时锚点还没出图 → 到执行这张时再补一次参考图。

    retry-failed / generate-rest 在「锚点失败」时只能按当时状态发 payload（参考图为空）。
    如果锚点是同一条链的链头，等轮到后面几张时它往往已经成功了——此时补上参考图，
    整组才能保持同一画风，而不是集体退化为纯文生图。
    只对「贴图批量、非锚点、payload 里本来就没有参考图」的行生效，且必须仍是
    sort_order==0 的成功行，避免拿错基准。返回值是新的 payload 副本（不改 job 行）。
    """
    if payload.get("referenceAssetIds") or not payload.get("stickerSetId"):
        return payload
    image_id = payload.get("stickerImageId")
    if not image_id:
        return payload
    image = db.get(models.StickerImage, image_id)
    if image is None or image.sort_order == 0:
        return payload
    anchor = db.scalar(
        select(models.StickerImage)
        .where(
            models.StickerImage.set_id == image.set_id,
            models.StickerImage.sort_order == 0,
            models.StickerImage.status == "succeeded",
            models.StickerImage.asset_id.is_not(None),
        )
    )
    if anchor is None:
        return payload
    return {**payload, "referenceAssetIds": [anchor.asset_id]}


def _load_reference_images(db, job: models.BackgroundJob, payload: dict) -> list[tuple[bytes, str, str]]:
    """读取参考图素材；文件缺失或不属于任务创建者时明确失败。"""
    references: list[tuple[bytes, str, str]] = []
    for asset_id in payload.get("referenceAssetIds") or []:
        asset = db.get(models.Asset, asset_id)
        if not asset or asset.owner_user_id != job.owner_user_id:
            raise JobFailure("asset_not_found", "参考图素材不存在")
        path = image_service.storage_path(get_settings().storage_dir, asset.storage_key)
        if not path.exists():
            raise JobFailure("asset_not_found", "参考图文件已丢失")
        references.append((path.read_bytes(), asset.mime_type, f"{asset.id}{_ext(asset.mime_type)}"))
    return references


def _builtin_reference(number: str | None, model_code: str | None, room: int, skip_file: bool = False) -> tuple[bytes, str, str] | None:
    """按内置手绘风格补参考图；该风格不需要参考图时返回 None。

    选了风格却读不到参考图时明确失败，不静默降级成无参考图生成。
    """
    if not number:
        return None
    session = SessionLocal()
    try:
        style = session.scalar(
            select(models.HanddrawStyle).where(
                or_(
                    models.HanddrawStyle.style_number == str(number).strip().upper(),
                    models.HanddrawStyle.style_number == handdraw.normalize_style_number(number),
                )
            )
        )
        if style is None:
            raise JobFailure("style_not_found", f"手绘风格不存在：{number}")
        activation = handdraw.resolve_activation(style, model_code)
        if not activation.need_reference:
            return None
        if skip_file:
            return b"", "image/webp", ""
        path = handdraw.resolve_reference_file(style)
        if path is None:
            raise JobFailure("reference_missing", f"手绘风格 {style.style_number} 的参考图缺失")
        if room <= 0:
            raise JobFailure("too_many_references", "内置参考图与所选素材合计超出 4 张上限")
        return path.read_bytes(), "image/webp", f"{style.style_number}.webp"
    except ValueError as exc:
        raise JobFailure("style_not_found", str(exc)) from exc
    finally:
        session.close()


def _verify_frozen_builtin_plan(payload: dict, *, actual: bool) -> None:
    """复核入队时冻结的手绘参考图计划与执行时重算的结论一致。

    提示词在入队时已承诺「随请求附参考图」或「仅文字风格」；执行期模型能力
    或策略若漂移，两种生成方式不再可互换——明确失败，绝不静默改写生成方式。
    """
    plan = payload.get("builtinReferencePlan")
    if not isinstance(plan, dict) or not plan:
        return
    promised = bool(plan.get("attach"))
    if promised != actual:
        raise JobFailure(
            "builtin_reference_plan_changed",
            "手绘参考图计划与当前模型能力不一致，请重新预览后再生成",
        )
    if promised and str(plan.get("styleNumber") or "") != str(
        payload.get("builtinReferenceStyleNumber") or ""
    ):
        raise JobFailure(
            "builtin_reference_plan_changed",
            "手绘参考图计划与实际附加的风格编号不一致，请重新预览后再生成",
        )


def _handle_ai_image(db, job: models.BackgroundJob) -> dict:
    payload = job.payload or {}
    # 批量任务在真正读取参考图/调用供应商之前再确认一次所有权；失去租约时
    # 直接退出，避免启动新的付费请求。
    _ensure_batch_lease(job)
    # 统一负向词/种子管道（地基契约 §7）：这里只读取并透传，不做业务拼装。
    # 下游 generate_images 按供应商能力决定独立字段 / 文本兜底，并写回 merge_meta。
    negative_prompt = payload.get("negativePrompt")
    raw_seed = payload.get("seed")
    merge_meta: dict = {}
    try:
        seed = int(raw_seed) if raw_seed is not None else None
    except (TypeError, ValueError):
        # payload 是边界数据：种子格式非法时忽略并如实标注，不让整次任务崩掉。
        seed = None
        merge_meta["seed_ignored"] = True
    prompt = payload.get("prompt") or ""
    # 贴图创作：风格句只在执行器里拼一次，模块层不再重复拼接。非贴纸任务无此键，行为零变化。
    sticker_style_id = payload.get("stickerStyleId")
    if sticker_style_id is not None:
        from . import sticker_styles as _sticker_styles

        style = _sticker_styles.STYLES.get(sticker_style_id)
        if style is None:
            raise JobFailure("sticker_style_unknown", f"未知贴图风格：{sticker_style_id}")
        prompt = f"{prompt} {style['prompt_suffix']}".strip()
    user = db.get(models.User, job.owner_user_id)
    workspace = default_workspace(db, user)
    if payload.get("storyboardProjectId"):
        project = db.get(models.StoryboardProject, payload["storyboardProjectId"])
        if not project or project.owner_user_id != job.owner_user_id:
            raise JobFailure("storyboard_not_found", "分镜项目不存在")
        workspace = db.get(models.Workspace, project.workspace_id)
        if not workspace or workspace.owner_user_id != job.owner_user_id:
            raise JobFailure("workspace_not_found", "分镜工作区不存在")
    if payload.get("characterId"):
        # 角色是用户级的，没有所属工作区；入队时已解析好默认工作区
        if payload.get("workspaceId"):
            candidate = db.get(models.Workspace, payload["workspaceId"])
            if candidate and candidate.owner_user_id == job.owner_user_id:
                workspace = candidate
    explicit_references = bool(payload.get("referenceAssetIds")) and not any(
        payload.get(key) for key in ("stickerSetId", "storyboardShotId", "characterId")
    )
    payload = _fill_late_anchor_reference(db, payload)
    references = _load_reference_images(db, job, payload)
    provider = image_provider.resolve_image_provider(db, job.owner_user_id, payload.get("modelId"))
    model_code = provider.get("modelCode") if provider else None
    model_id = payload.get("modelId")
    # 该供应商已被证实不支持 /images/edits 时直接走文生图，不再白烧一发注定失败的请求。
    # 探测结果记在模型 catalog 的 options.supportsEdits 上，图片生成与贴图共用一份。
    # 环境变量供应商没有 catalog 行，provider_supports_edits 返回 None，每次现探。
    unsupported = image_provider.provider_supports_edits(db, job.owner_user_id, model_id) is False
    plan = payload.get("builtinReferencePlan")
    if isinstance(plan, dict) and "modelCode" in plan and (
        ((provider or {}).get("modelId") or "__env__") != plan.get("modelId")
        or model_code != plan.get("modelCode")
    ):
        raise JobFailure("builtin_reference_plan_changed", "手绘风格绑定的模型已变化，请重新预览")
    # 新计划记录不附图时的风格编号，以便检测排队期间激活策略变更。
    check_number = plan.get("styleNumber") if isinstance(plan, dict) and "sha256" in plan else payload.get("builtinReferenceStyleNumber")
    builtin = _builtin_reference(
        check_number,
        model_code,
        handdraw.MAX_REFERENCES - len(references),
        skip_file=unsupported or (isinstance(plan, dict) and not plan.get("attach")),
    )
    if isinstance(plan, dict) and plan.get("textOnlyFallback"):
        if not unsupported or builtin is None:
            raise JobFailure("builtin_reference_plan_changed", "手绘风格参考图策略已变化，请重新预览")
        builtin = None
    if isinstance(plan, dict) and plan.get("attach") and not unsupported and builtin is not None:
        if not plan.get("sha256") or hashlib.sha256(builtin[0]).hexdigest() != plan["sha256"]:
            raise JobFailure("builtin_reference_plan_changed", "手绘参考图已变化，请重新预览后生成")
    edits_known_unsupported = bool(references or builtin) and unsupported
    if edits_known_unsupported and (payload.get("strictReferences") or explicit_references):
        raise JobFailure("edits_unsupported", "当前模型不支持参考图编辑，请移除参考图或更换模型")
    if edits_known_unsupported and payload.get("stickerSetId"):
        anchor_desc = _sticker_anchor_desc(db, payload)
        if anchor_desc:
            prompt = f"{prompt}, consistent with: {anchor_desc}"
    if edits_known_unsupported:
        references = []
    if builtin is not None and not edits_known_unsupported:
        references = [builtin, *references]
    # 复核入队时冻结的手绘参考图计划：promised = 提示词承诺了随请求附风格图，
    # actual = 扣掉「模型已知不支持」这一显式降级后实际会发出的图。两者不一致
    # 说明模型能力或策略在排队期间漂移，提示词与请求将对不上——明确失败。
    _verify_frozen_builtin_plan(
        payload,
        actual=builtin is not None and not edits_known_unsupported,
    )
    degraded_to_text = edits_known_unsupported
    # 结果追溯：实际发出的参考图里，内置风格图与用户素材要分开记账。
    builtin_reference_used = builtin is not None and not edits_known_unsupported
    sent_user_reference_count = len(references) - (1 if builtin_reference_used else 0)
    probe_snapshot = image_provider.edits_probe_snapshot(db, provider) if references else None
    # 最后一道起步栅栏：租约失效就不发起供应商请求。
    _ensure_batch_lease(job)
    try:
        images = image_provider.generate_images(
            db,
            job.owner_user_id,
            prompt=prompt,
            aspect_ratio=payload.get("aspectRatio") or "3:4",
            count=int(payload.get("count") or 1),
            model_id=model_id,
            reference_images=references or None,
            negative_prompt=negative_prompt,
            seed=seed,
            merge_meta=merge_meta,
            **({"exact_aspect": True} if payload.get("exactAspect") is True else {}),
        )
    except image_provider.ImageProviderUnavailable as exc:
        # 供应商不支持 /images/edits（典型表现 404）时降级为纯文生图重试，
        # 图片生成与贴图批量都适用：丢弃参考图不该让整次任务失败。
        # 贴图的一致性走 Q10-B：把锚点图反推成英文描述拼进 prompt（每集合只反推一次，
        # 结果缓存在集合行上）；反推不可用时退回仅风格句。其他错误照常上抛。
        if not (
            references
            and exc.code == "edits_unsupported"
        ):
            raise JobFailure(exc.code, exc.message, exc.code in RETRYABLE_CODES) from exc
        # 记住这家供应商不支持 edits，后续任务直接跳过白烧的一发
        image_provider.mark_edits_unsupported(db, probe_snapshot)
        if payload.get("strictReferences") or explicit_references:
            raise JobFailure("edits_unsupported", "供应商不支持参考图编辑；请移除参考图或更换模型后重新提交") from exc
        # 冻结计划承诺过附风格参考图：提示词已写明「随请求附图」，此时降级成
        # 纯文生图会让提示词与实际请求不一致。明确失败让用户重新预览/换模型。
        plan = payload.get("builtinReferencePlan")
        if isinstance(plan, dict) and plan.get("attach"):
            raise JobFailure(
                "edits_unsupported",
                "供应商不支持参考图编辑，手绘风格无法按提示词附上参考图；请更换模型后重新预览并生成",
            ) from exc
        if payload.get("stickerSetId"):
            anchor_desc = _sticker_anchor_desc(db, payload)
            if anchor_desc:
                prompt = f"{prompt}, consistent with: {anchor_desc}"
        degraded_to_text = True
        builtin_reference_used = False
        sent_user_reference_count = 0
        _ensure_batch_lease(job)
        images = image_provider.generate_images(
            db,
            job.owner_user_id,
            prompt=prompt,
            aspect_ratio=payload.get("aspectRatio") or "3:4",
            count=int(payload.get("count") or 1),
            model_id=model_id,
            reference_images=None,
            negative_prompt=negative_prompt,
            seed=seed,
            merge_meta=merge_meta,
            **({"exact_aspect": True} if payload.get("exactAspect") is True else {}),
        )
    # 供应商返回后、落盘入库前再核查：所有者可在等待期间终止任务。
    # 失去租约时丢弃本次返回，不写 Asset、不产生任何终态副作用。
    _ensure_batch_lease(job)
    asset_ids: list[str] = []
    stored: list[models.Asset] = []
    try:
        for index, (raw, mime) in enumerate(images, start=1):
            # 每写一张前再核查一次；失去租约时回滚并清理已写入的文件。
            _ensure_batch_lease(job)
            asset = _store_asset(
                db,
                user,
                workspace.id,
                raw,
                mime,
                f"ai-{index}-{uuid.uuid4().hex[:6]}",
                source_type="generated",
                prompt=prompt,
                license_note="AI 生成，发布前请确认平台内容规范与商用授权",
            )
            stored.append(asset)
            asset_ids.append(asset.id)
        if not asset_ids:
            # 供应商路径正常时会抛错而不是返回空列表；这里是最后一道闸：
            # 没有 asset 就绝不能把图行标成 succeeded（会出现「成功但没图」的格子）。
            raise JobFailure("empty_provider_response", "图像供应商未返回任何图片")
        # 与提交流程同一事务的栅栏：并发终止时资产不会落库。
        _assert_batch_lease_for_write(db, job)
        db.commit()
    except LeaseLost:
        db.rollback()
        for asset in stored:
            try:
                image_service.storage_path(get_settings().storage_dir, asset.storage_key).unlink(
                    missing_ok=True
                )
            except OSError as exc:
                logger.warning("清理失去租约任务的素材文件失败 %s：%s", asset.storage_key, exc)
        raise
    # 资产生效后、业务回写前再核查：失去租约时不再推进下游业务状态。
    _ensure_batch_lease(job)
    # 贴图创作：把首张 asset 幂等回写到对应图行，并按集合终态推进集合状态。
    # 按 payload.stickerImageId 定位而不是 job_id——enqueue_chain 在任务开始执行前
    # 不会把 job_id 写回图行，用 job_id 匹配会永远找不到行（真实批量路径踩过的坑）。
    if payload.get("stickerImageId"):
        _apply_sticker_success(db, job, asset_ids, payload["stickerImageId"])
    if payload.get("storyboardShotId"):
        _apply_storyboard_success(db, job, asset_ids, payload)
    if payload.get("characterId"):
        _apply_character_image_success(db, job, asset_ids, payload, degraded_to_text, prompt)
    return {
        "assetIds": asset_ids,
        "count": len(asset_ids),
        # 追溯快照：最终提示词、实际解析到的模型，以及参考图真实使用情况。
        "prompt": prompt,
        "model": {
            "requested": model_id,
            "resolved": (provider or {}).get("modelId"),
            "code": model_code,
        },
        "references": {
            "requestedAssetIds": list(payload.get("referenceAssetIds") or []),
            "sentUserCount": sent_user_reference_count,
            "builtinStyleNumber": (
                payload.get("builtinReferenceStyleNumber") if builtin_reference_used else None
            ),
            "droppedForUnsupportedModel": bool(degraded_to_text),
        },
        # 前端要把结果直接写进正文，这里顺带给出可匿名访问的签名直链
        "assetUrls": [_signed_asset_url(aid) for aid in asset_ids],
        # 参考图被丢弃时如实告知：画风只剩文字描述，不是静默降级
        "degradedToText": degraded_to_text,
        "notice": (
            "该供应商不支持参考图编辑，已按纯文生图生成，画风仅由文字描述决定"
            if degraded_to_text
            else ""
        ),
        # 统一负向词/种子管道：明示生效方式，避免「静默声称已生效」。
        "negativePromptMerged": bool(merge_meta.get("negative_prompt_merged")),
        "seedApplied": bool(merge_meta.get("seed_applied")),
        "seedIgnored": bool(merge_meta.get("seed_ignored")),
        # 分镜统一风格快照原样带入结果，供历史镜头追溯（不传则 None）。
        "styleSnapshot": payload.get("styleSnapshot"),
        **({"studioSnapshot": payload["studioSnapshot"]} if payload.get("studioSnapshot") else {}),
    }


def _apply_storyboard_success(db, job, asset_ids: list[str], payload: dict) -> None:
    shot = db.get(models.StoryboardShot, payload.get("storyboardShotId"))
    stage = payload.get("generationStage")
    if not shot or shot.deleted_at is not None or stage not in ("sketch", "final"):
        return
    scene = db.get(models.StoryboardScene, shot.scene_id)
    project = db.get(models.StoryboardProject, scene.project_id) if scene else None
    if not scene or scene.deleted_at is not None or not project or project.deleted_at is not None:
        return
    if shot.generation_version != payload.get("generationVersion"):
        return
    if getattr(shot, f"{stage}_job_id") != job.id:
        return
    if stage == "sketch":
        shot.sketch_asset_id = asset_ids[0] if asset_ids else None
        shot.sketch_status = "succeeded"
        shot.sketch_error = None
    else:
        shot.final_asset_ids = asset_ids
        shot.final_status = "succeeded"
        shot.final_error = None
    db.commit()


def _apply_character_image_success(
    db, job: models.BackgroundJob, asset_ids: list[str], payload: dict,
    degraded_to_text: bool, prompt: str,
) -> None:
    """角色参考图出图后回写候选位：只认 jobId 匹配的占位，任务被替换则静默跳过。"""
    row = db.get(models.Character, payload.get("characterId"))
    if not row or row.owner_user_id != job.owner_user_id or row.deleted_at is not None:
        return
    pending = [dict(item) for item in (row.pending_images or [])]
    hit = next((item for item in pending if item.get("jobId") == job.id), None)
    if hit is None:
        return
    hit["status"] = "succeeded"
    hit["assetId"] = asset_ids[0] if asset_ids else None
    hit["degraded"] = bool(degraded_to_text)
    hit["prompt"] = prompt[:4000]
    row.pending_images = pending
    db.commit()


def _apply_storyboard_failure(db, job: models.BackgroundJob) -> None:
    payload = job.payload or {}
    shot = db.get(models.StoryboardShot, payload.get("storyboardShotId"))
    if not shot or shot.deleted_at is not None or shot.generation_version != payload.get("generationVersion"):
        return
    scene = db.get(models.StoryboardScene, shot.scene_id)
    project = db.get(models.StoryboardProject, scene.project_id) if scene else None
    if not scene or scene.deleted_at is not None or not project or project.deleted_at is not None:
        return
    stage = payload.get("generationStage")
    if stage in ("sketch", "final") and getattr(shot, f"{stage}_job_id") == job.id:
        setattr(shot, f"{stage}_status", "failed")
        setattr(shot, f"{stage}_error", job.error_message or job.error_code or "生成失败")
        db.commit()


def _merge_set_meta(db, set_id: str, **updates) -> dict:
    """原子合并贴图集 meta_json 的若干键。

    直接 `row.meta_json = {**old, ...}` 是整列覆盖：另一个会话若持着旧快照
    （如先取集合、再写 anchor_desc），会把对方刚写的键抹掉。这里在写之前
    强制从库里重读一次（populate_existing 覆盖 identity map 里的旧对象），
    把丢更新窗口压到同一事务内。
    """
    fresh = db.execute(
        select(models.StickerSet)
        .where(models.StickerSet.id == set_id)
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if fresh is None:
        return {}
    merged = {**(fresh.meta_json or {}), **updates}
    fresh.meta_json = merged
    db.commit()
    return merged


def _merge_set_meta_remove(db, set_id: str, *keys: str) -> None:
    """从集合 meta_json 删掉若干键（同样先重读再合并，避免覆盖并发写入）。"""
    fresh = db.execute(
        select(models.StickerSet)
        .where(models.StickerSet.id == set_id)
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if fresh is None:
        return
    meta = dict(fresh.meta_json or {})
    if not any(key in meta for key in keys):
        return
    for key in keys:
        meta.pop(key, None)
    fresh.meta_json = meta


def _sticker_anchor_desc(db, payload: dict) -> str:
    """锚点图的「画风签名」（Q10-B 一致性兜底），缓存在集合 meta_json.anchor_desc。

    用 STYLE_SIGNATURE_SYSTEM 只提取可迁移画法（技法/色板/光线/质感/构图），
    刻意排除主体——主体由各张画面描述负责，避免锚点内容污染整组。
    每个集合只调一次视觉模型；失败记哨兵值不再重试，降级为仅风格句。

    锚点必须是 sort_order==0 的那张（图序第一张），不能「取第一个有 asset 的行」——
    done 集合重排、或锚点尚未成功而中间张先出图时，那样会拿中间张的画风去锚定全组。
    """
    sticker_set = db.get(models.StickerSet, payload.get("stickerSetId") or "")
    if sticker_set is None:
        return ""
    meta = sticker_set.meta_json or {}
    if "anchor_desc" in meta:
        return str(meta["anchor_desc"])
    anchor = db.scalar(
        select(models.StickerImage)
        .where(
            models.StickerImage.set_id == sticker_set.id,
            models.StickerImage.sort_order == 0,
            models.StickerImage.asset_id.is_not(None),
        )
    )
    if anchor is None:
        # 正常情况下锚点未就绪时批量生成不会开跑；拿不到就退回仅风格句，
        # 宁可少一层一致性，也不要拿错误基准污染整组。
        return ""
    asset = db.get(models.Asset, anchor.asset_id)
    desc = ""
    if asset is not None:
        try:
            path = image_service.storage_path(get_settings().storage_dir, asset.storage_key)
            if path.is_file():
                desc = image_provider.interrogate_image(
                    db,
                    sticker_set.owner_user_id,
                    image_bytes=path.read_bytes(),
                    mime_type=asset.mime_type,
                    system_prompt=image_provider.STYLE_SIGNATURE_SYSTEM,
                    user_text="Extract this image's style signature.",
                ).strip()
        except Exception as exc:  # noqa: BLE001 —— 反推失败不阻塞生成，降级为仅风格句
            from ..core.logging import get_logger

            get_logger("job_runner.sticker").warning("锚点画风提取失败，降级为仅风格句：%s", exc)
            desc = ""
    desc = _style_signature_guard(desc)[:400] if desc else ""
    _merge_set_meta(db, sticker_set.id, anchor_desc=desc)
    return desc


# VLM 偶尔无视指令把锚点主体带进画风签名（典型：a man walking / the Eiffel Tower）。
# 这些词会污染其余各张的画面描述：先按逗号切段，整段含主体词的丢弃（风格词与主体词
# 很少同段）；只剩冠词等碎片的段也丢掉。剩余太短说明签名基本被主体占满，整体弃用。
_SUBJECT_TOKEN_RE = re.compile(
    r"\b(?:man|men|woman|women|person|people|person's|child|children|boy|girl|crowd|"
    r"building|tower|bridge|street|cityscape|skyline|room|interior|table|chair|car|"
    r"vehicle|cat|dog|bird|horse|tree|forest|mountain|beach|ocean|sea|lake|food|dish|"
    r"meal|cup|mug|bottle|book|phone|laptop|screen|logo|sign|poster|banner|"
    r"eiffel|statue|monument|temple|church|mosque|castle)\b",
    re.IGNORECASE,
)
_STOPWORD_ONLY_RE = re.compile(r"^(?:the|a|an|this|that|with|and|of|in|on|to|its|their)?[\s.]*$", re.IGNORECASE)


def _style_signature_guard(text: str) -> str:
    kept = []
    for segment in re.split(r"[,;\n]", text):
        seg = segment.strip(" .")
        if not seg or _STOPWORD_ONLY_RE.match(seg):
            continue
        if _SUBJECT_TOKEN_RE.search(seg):
            continue
        kept.append(seg)
    cleaned = ", ".join(kept)
    return cleaned if len(cleaned) >= 20 else ""


def _apply_sticker_success(
    db, job: models.BackgroundJob, asset_ids: list[str], image_id: str | None = None
) -> None:
    """仅在任务仍运行且图片仍由该任务持有时原子回写。"""
    # Lock the job row through a conditional write, serializing against cancel.
    # A stale in-memory job object must never authorize the business write.
    owned = db.execute(update(models.BackgroundJob).where(
        models.BackgroundJob.id == job.id,
        models.BackgroundJob.status == "running",
    ).values(status="running").execution_options(synchronize_session=False)).rowcount
    if owned != 1:
        return
    image = db.scalar(select(models.StickerImage).where(
        models.StickerImage.id == image_id if image_id else models.StickerImage.job_id == job.id
    ))
    if image is None:
        return
    new_asset_id = asset_ids[0] if asset_ids else image.asset_id
    changed = db.execute(
        update(models.StickerImage)
        .where(models.StickerImage.id == image.id, models.StickerImage.job_id == job.id)
        .values(
            asset_id=new_asset_id,
            status="succeeded",
            error_code=None,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    if changed != 1:
        return
    db.expire(image)
    # done 集合的单张重抽：finalize 不会再跑，新 asset 必须当场补盖 sticker 标记，
    # 否则素材库会把它归到「AI 生成」破坏归档不变量。
    sticker_set = db.get(models.StickerSet, image.set_id)
    if sticker_set is not None and sticker_set.status == "done" and asset_ids:
        asset = db.get(models.Asset, new_asset_id)
        if asset is not None and asset.owner_user_id == job.owner_user_id:
            asset.source_type = "sticker"
    # 锚点换图即作废画风签名缓存：旧签名描述的是上一张锚点，继续用它对齐会让
    # 这一轮其余几张往已经不在的基准上靠。下一张需要时按新锚点重新提取。
    # 用 _merge_set_meta_remove 重读后合并，避免拿本会话的旧快照把并发写入的键抹掉。
    if image.sort_order == 0:
        _merge_set_meta_remove(db, image.set_id, "anchor_desc")
    siblings = db.scalars(
        select(models.StickerImage).where(models.StickerImage.set_id == image.set_id)
    ).all()
    if siblings and all(row.status == "succeeded" for row in siblings):
        db.execute(
            update(models.StickerSet)
            .where(
                models.StickerSet.id == image.set_id,
                models.StickerSet.status != "done",
            )
            .values(status="review")
        )
    db.commit()


def _signed_asset_url(asset_id: str) -> str:
    """素材的签名直链（相对路径）。<img src> 带不了 Authorization，只能靠签名。"""
    return f"{get_settings().api_prefix}/assets/{asset_id}/raw?{sign_asset_url(asset_id)}"


def _handle_image_processing(db, job: models.BackgroundJob) -> dict:
    payload = job.payload or {}
    source = db.get(models.Asset, payload.get("assetId"))
    if not source or source.owner_user_id != job.owner_user_id:
        raise JobFailure("asset_not_found", "指定的素材不存在")
    settings = get_settings()
    path = image_service.storage_path(settings.storage_dir, source.storage_key)
    if not path.is_file():
        raise JobFailure("asset_file_missing", "素材原文件不存在")
    operation = payload.get("operation")
    if operation not in image_service.OPERATIONS:
        raise JobFailure("unsupported_operation", f"不支持的操作：{operation}")
    try:
        outputs = image_service.apply_operation(
            path.read_bytes(), operation, payload.get("options") or {}
        )
    except image_service.ImageValidationError as exc:
        raise JobFailure("invalid_image", str(exc)) from exc
    user = db.get(models.User, job.owner_user_id)
    asset_ids: list[str] = []
    for index, (output, mime, _size) in enumerate(outputs, start=1):
        suffix = f"-{index}" if len(outputs) > 1 else ""
        asset = _store_asset(
            db,
            user,
            source.workspace_id,
            output,
            mime,
            f"{source.original_name}-{operation}{suffix}",
            source_type="derived",
            parent_asset_id=source.id,
        )
        asset_ids.append(asset.id)
    image_job = db.get(models.ImageJob, payload.get("imageJobId"))
    if image_job:
        image_job.status = "succeeded"
        image_job.progress = 100
        image_job.output_asset_ids = asset_ids
        image_job.completed_at = _utcnow()
    db.commit()
    return {
        "assetIds": asset_ids,
        "operation": operation,
        "panelCount": len(asset_ids),
        "assetUrls": [_signed_asset_url(aid) for aid in asset_ids],
    }


def _handle_platform_sync(db, job: models.BackgroundJob) -> dict:
    payload = job.payload or {}
    account = db.get(models.ConnectedAccount, payload.get("accountId"))
    if not account:
        raise JobFailure("account_not_found", "平台账号不存在")
    sync_job = db.get(models.PlatformSyncJob, payload.get("syncJobId"))
    if sync_job:
        sync_job.status = "running"
        sync_job.started_at = _utcnow()
        db.commit()

    connector = registry.get_connector(account.platform, db)
    access_token = decrypt_secret(account.access_token_ciphertext)
    if not getattr(connector, "configured", False):
        raise JobFailure("connector_unavailable", "该平台尚未配置官方应用凭据，无法采集数据")
    if not access_token:
        raise JobFailure("authorization_required", "账号未完成官方 OAuth 授权，无法采集数据")

    try:
        if (payload.get("syncType") or "account") == "account":
            records = connector.sync_account_metrics(
                access_token=access_token, cursor=(sync_job.cursor if sync_job else None)
            )
        else:
            records = connector.sync_content_metrics(
                access_token=access_token, cursor=(sync_job.cursor if sync_job else None)
            )
    except registry.ConnectorUnavailable as exc:
        raise JobFailure("connector_unavailable", str(exc)) from exc
    if not isinstance(records, list):
        raise JobFailure("invalid_platform_response", "平台返回的数据格式不符合适配器契约")

    written = 0
    for record in records:
        metrics = record.get("metrics")
        if not isinstance(metrics, dict) or not metrics:
            continue  # 缺失指标不填 0
        db.add(
            models.MetricSnapshot(
                owner_user_id=account.owner_user_id,
                connected_account_id=account.id,
                platform=account.platform,
                remote_content_id=record.get("remoteContentId"),
                normalized_metrics=metrics,
                raw_metrics=record.get("raw") or {},
                source="api",
            )
        )
        written += 1
    account.last_synced_at = _utcnow()
    if sync_job:
        sync_job.status = "succeeded"
        sync_job.completed_at = _utcnow()
        sync_job.cursor = payload.get("nextCursor") or sync_job.cursor
    db.commit()
    return {"records": written, "syncedAt": account.last_synced_at.isoformat()}


def _handle_platform_publish(db, job: models.BackgroundJob) -> dict:
    payload = job.payload or {}
    publish_job = db.get(models.PublishJob, payload.get("publishJobId"))
    if not publish_job:
        raise JobFailure("publish_job_not_found", "发布任务不存在")
    is_draft = (publish_job.target or "publish") == "draft" or payload.get("target") == "draft"
    if is_draft:
        if publish_job.owner_user_id != job.owner_user_id:
            raise JobFailure("forbidden", "草稿推送任务归属不匹配")
        now = _utcnow()
        when = publish_job.scheduled_at
        if when is not None and (when.replace(tzinfo=timezone.utc) if when.tzinfo is None else when) > now:
            return {"skipped": "not_due"}
        history = [*(publish_job.status_history or []), publish_state.history_entry(
            publish_state.PUBLISHING, note="开始推送公众号草稿箱",
        )]
        claimed = db.execute(update(models.PublishJob).where(
            models.PublishJob.id == publish_job.id,
            models.PublishJob.status.in_([publish_state.QUEUED, publish_state.APPROVED]),
            models.PublishJob.remote_content_id.is_(None),
        ).values(status=publish_state.PUBLISHING, status_history=history)
            .execution_options(synchronize_session=False)).rowcount
        db.commit()
        if claimed != 1:
            return {"skipped": "already_claimed_or_cancelled"}
        db.refresh(publish_job)
    account = db.get(models.ConnectedAccount, publish_job.connected_account_id)
    if not account or account.owner_user_id != job.owner_user_id:
        raise JobFailure("account_not_found", "平台账号不存在或无权访问")
    if is_draft:
        return _handle_wechat_draft(db, job, publish_job, account)
    connector = registry.get_connector(account.platform, db)
    access_token = decrypt_secret(account.access_token_ciphertext)
    try:
        publish_state.apply_transition(
            publish_job, publish_state.PUBLISHING, actor="system", note="开始提交平台发布"
        )
        db.commit()
        result = connector.publish(
            access_token=access_token, payload=publish_job.payload_snapshot or {}
        )
    except registry.ConnectorUnavailable as exc:
        raise JobFailure("connector_unavailable", str(exc)) from exc
    remote_id = (result or {}).get("remoteContentId")
    if not remote_id:
        raise JobFailure("invalid_platform_response", "平台未返回内容 ID，需人工核实是否已发布")
    publish_job.remote_content_id = remote_id
    publish_state.apply_transition(
        publish_job, publish_state.SUCCEEDED, actor="system", note="平台发布成功"
    )
    db.commit()
    return {"remoteContentId": remote_id}


def _novel_complete(
    db,
    user_id: str,
    prompt: str,
    *,
    model_id: str | None = None,
    apply_default: bool = True,
    explicit: bool = False,
    meta: dict | None = None,
) -> str:
    """同步拼一次模型文本。测试 monkeypatch 这个函数，避免打网。

    - 不传 model_id：默认模型排候选链首位，失败逐个降级；
    - 显式指定 / 入队快照：钉死该模型，失败明确报错并带供应商原因，绝不偷偷换模型；
    - apply_default=False：队列任务严格按入队快照执行，不受之后修改默认模型影响；
    - meta（可变 dict）：回填实际使用的模型信息，供 job.result 如实回报。
    """
    from . import ai_gateway, novel_rewrite

    try:
        selection = novel_rewrite.resolve_novel_selection(
            db,
            user_id,
            model_id=model_id,
            apply_default=apply_default,
            explicit=explicit,
        )
    except ai_gateway.InvalidModelSelection as exc:
        raise JobFailure(exc.code, exc.message, retryable=False) from exc

    candidates = [
        (connection, model_code, entry_id)
        for (connection, model_code), entry_id in zip(
            selection["candidates"], selection["entryIds"]
        )
        if connection is not None and model_code and model_code != "unconfigured"
    ]
    if not candidates:
        raise JobFailure(
            "provider_unavailable",
            "尚未配置可用的文本模型连接；请在「系统 → 模型管理」登记并测试通过后重试",
            retryable=False,
        )

    async def _collect() -> str:
        failures: list[str] = []
        for index, (connection, model_code, entry_id) in enumerate(candidates):
            parts: list[str] = []
            error: dict | None = None
            async for event in ai_gateway.stream_text(
                db,
                connection=connection,
                model_code=model_code,
                task_type="novel",
                prompt=prompt,
                system_prompt=novel_rewrite.NOVEL_SYSTEM_RULES,
            ):
                name = event.get("event")
                data = event.get("data") or {}
                if name == "generation.delta":
                    parts.append(data.get("text") or "")
                elif name == "generation.error":
                    error = data
            # 出错时整个候选作废（即使已吐了几个字），换下一个重新生成，
            # 避免把两个模型的半截正文拼成一章。
            text = "".join(parts)
            if error is None and text.strip():
                if meta is not None:
                    meta.update(
                        {
                            "modelCode": model_code,
                            "modelId": entry_id,
                            "provider": connection.provider_type,
                            "fallbackUsed": index > 0,
                            "defaultModelIgnored": selection["defaultModelIgnored"],
                            "pinned": selection["pinned"],
                        }
                    )
                return text
            reason = (error or {}).get("message") or "模型没有返回正文"
            failures.append(f"{model_code}：{reason}")
            logger.warning(
                "[novel] 模型 %s 调用失败，尝试下一个候选：%s", model_code, reason[:200]
            )
            if selection["pinned"]:
                # 显式选中 / 快照钉死：不降级，让错误原样冒出去
                break
        raise JobFailure(
            "provider_unavailable",
            "所有文本模型均不可用 → " + "；".join(failures)[:500],
            retryable=False,
        )

    return asyncio.run(_collect())


def _handle_novel(db, job: models.BackgroundJob) -> dict:
    kind = job.kind
    if kind == "novel.extract":
        return _handle_novel_extract(db, job)
    if kind == "novel.rewrite":
        return _handle_novel_rewrite(db, job)
    if kind == "novel.continue":
        return _handle_novel_continue(db, job)
    raise JobFailure("unknown_kind", f"未注册的小说任务：{kind}")


def _handle_novel_extract(db, job: models.BackgroundJob) -> dict:
    from . import novel_rewrite

    payload = job.payload or {}
    project = db.get(models.NovelProject, payload.get("novelProjectId"))
    if not project or project.owner_user_id != job.owner_user_id:
        raise JobFailure("not_found", "小说项目不存在", retryable=False)
    meta: dict = {}
    raw = _novel_complete(
        db,
        job.owner_user_id,
        novel_rewrite.build_extract_prompt(project.source_text),
        model_id=payload.get("modelId"),
        explicit=bool(payload.get("modelExplicit")),
        apply_default=False,
        meta=meta,
    )
    characters, aliases = novel_rewrite.parse_extract(raw)
    from . import novel_continue
    db.expire_all()
    project = novel_continue.lock_project(db, payload.get('novelProjectId'))
    if not project:
        raise JobFailure('not_found', '小说项目不存在', retryable=False)
    novel_rewrite.apply_extract(db, project, characters, aliases)
    db.commit()
    return {"characters": len(characters), "aliases": len(aliases), **meta}


def _handle_novel_rewrite(db, job: models.BackgroundJob) -> dict:
    from . import novel_rewrite

    payload = job.payload or {}
    chapter = db.get(models.NovelChapter, payload.get("novelChapterId"))
    if not chapter:
        raise JobFailure("not_found", "章节不存在", retryable=False)
    project = db.get(models.NovelProject, chapter.project_id)
    if not project or project.owner_user_id != job.owner_user_id:
        raise JobFailure("not_found", "小说项目不存在", retryable=False)
    aliases = db.scalars(
        select(models.NovelAlias).where(models.NovelAlias.project_id == project.id)
    ).all()
    characters = db.scalars(
        select(models.NovelCharacter).where(models.NovelCharacter.project_id == project.id)
    ).all()
    prompt = novel_rewrite.build_rewrite_prompt(chapter, aliases, characters, project.rules or {})
    meta: dict = {}
    text = _novel_complete(
        db,
        job.owner_user_id,
        prompt,
        model_id=payload.get("modelId"),
        explicit=bool(payload.get("modelExplicit")),
        apply_default=False,
        meta=meta,
    )
    if not str(text or "").strip():
        raise JobFailure("empty_model_output", "模型没有返回正文", retryable=False)
    from . import novel_continue
    db.expire_all()
    project = novel_continue.lock_project(db, payload.get('novelProjectId'))
    chapter = db.get(models.NovelChapter, payload.get('novelChapterId'))
    if not project or not chapter:
        raise JobFailure('not_found', '小说项目或章节不存在', retryable=False)
    outcome = novel_rewrite.apply_rewrite_result(
        db, chapter, text, expected_version=payload["expectedVersion"]
    )
    db.commit()
    return {"outcome": outcome, **meta}


def _handle_novel_continue(db, job: models.BackgroundJob) -> dict:
    from . import novel_continue, novel_rewrite

    payload = job.payload or {}
    chapter = db.get(models.NovelChapter, payload.get("novelChapterId"))
    if not chapter:
        raise JobFailure("not_found", "章节不存在", retryable=False)
    project = db.get(models.NovelProject, chapter.project_id)
    if not project or project.owner_user_id != job.owner_user_id:
        raise JobFailure("not_found", "小说项目不存在", retryable=False)
    context_hash = payload.get('contextHash')
    if not context_hash:
        raise JobFailure('context_changed', '旧续写任务缺少上下文快照，请重试', retryable=False)
    if novel_continue.context_snapshot(db, project.id, chapter.sort_order) != context_hash:
        raise JobFailure('context_changed', '续写上下文已改变，请重试', retryable=False)
    accepted = db.scalars(
        select(models.NovelChapter)
        .where(
            models.NovelChapter.project_id == project.id,
            models.NovelChapter.status == "accepted",
            models.NovelChapter.stale.is_(False),
            models.NovelChapter.sort_order < chapter.sort_order,
            models.NovelChapter.id != chapter.id,
        )
        .order_by(models.NovelChapter.sort_order)
    ).all()
    previous = accepted[-1] if accepted else None
    aliases = db.scalars(
        select(models.NovelAlias).where(models.NovelAlias.project_id == project.id)
    ).all()
    characters = db.scalars(
        select(models.NovelCharacter).where(models.NovelCharacter.project_id == project.id)
    ).all()
    prompt = novel_continue.build_continue_prompt(
        accepted,
        previous.accepted_text if previous else "",
        characters,
        aliases,
        project.rules or {},
    )
    meta: dict = {}
    text = _novel_complete(
        db,
        job.owner_user_id,
        prompt,
        model_id=payload.get("modelId"),
        explicit=bool(payload.get("modelExplicit")),
        apply_default=False,
        meta=meta,
    )
    if not str(text or "").strip():
        raise JobFailure("empty_model_output", "模型没有返回正文", retryable=False)
    db.expire_all()
    project = novel_continue.lock_project(db, payload.get('novelProjectId'))
    chapter = db.get(models.NovelChapter, payload.get('novelChapterId'))
    if not project or not chapter:
        raise JobFailure('not_found', '小说项目或章节不存在', retryable=False)
    locked_job = db.scalars(select(models.BackgroundJob).where(models.BackgroundJob.id == job.id).with_for_update().execution_options(populate_existing=True)).first()
    if not locked_job or locked_job.status != 'running':
        raise JobFailure('job_cancelled', '续写任务已取消或结束', retryable=False)
    if novel_continue.context_snapshot(db, project.id, chapter.sort_order) != context_hash:
        raise JobFailure('context_changed', '续写上下文已改变，请重试', retryable=False)
    outcome = novel_rewrite.apply_rewrite_result(
        db, chapter, text, expected_version=payload["expectedVersion"]
    )
    scanned = chapter.draft_text if outcome == "applied" else ""
    warnings = novel_continue.scan_warnings(scanned, characters, aliases)
    result = {"outcome": outcome, "warnings": warnings, **meta}
    locked_job.status = 'succeeded'
    locked_job.progress = 100
    locked_job.result = result
    locked_job.completed_at = _utcnow()
    db.commit()
    return result


def _read_asset_bytes(asset: models.Asset) -> bytes:

    path = image_service.storage_path(get_settings().storage_dir, asset.storage_key)
    if not path.is_file():
        raise JobFailure("asset_file_missing", f"素材文件缺失：{asset.original_name}")
    return path.read_bytes()


def _handle_wechat_draft(
    db,
    job: models.BackgroundJob,
    publish_job: models.PublishJob,
    account: models.ConnectedAccount,
) -> dict:
    """把稿件推到公众号草稿箱：封面永久素材 → 正文图片 → draft/add。

    中间任何一步失败都带微信真实 errcode 说明，绝不写入假 media_id。
    """
    # 多账号：按任务所属账号取连接器（账号自有凭据优先，部署级默认凭据兜底）
    connector = registry.get_account_connector(account, db)
    if not isinstance(connector, WeChatMPConnector):
        raise JobFailure(
            "connector_unavailable",
            "该账号未绑定凭据，且未配置默认 AppID/AppSecret：请在账号上录入凭据或设置默认凭据",
        )
    if account.auth_source != "app_secret" or account.status != "connected":
        raise JobFailure(
            "authorization_required", "公众号账号未完成凭据绑定与验证，请重新「绑定并验证」"
        )

    snapshot = publish_job.payload_snapshot or {}
    assets: list[models.Asset] = []
    for asset_id in snapshot.get("assetIds") or []:
        asset = db.get(models.Asset, asset_id)
        if not asset or asset.owner_user_id != job.owner_user_id:
            raise JobFailure("asset_not_found", f"素材 {asset_id} 不存在或无权访问")
        assets.append(asset)
    if not assets:
        raise JobFailure("thumb_required", "微信草稿必须有封面图（第一张素材作为 thumb_media_id）")

    try:
        thumb_data, thumb_mime, thumb_name = wechat_article.prepare_thumb(
            _read_asset_bytes(assets[0])
        )
        thumb = connector.upload_thumb(
            db, data=thumb_data, filename=thumb_name, mime=thumb_mime
        )
        inline_urls: list[str] = []
        for asset in assets[1:]:
            data, mime, name = wechat_article.prepare_inline(_read_asset_bytes(asset))
            inline_urls.append(
                connector.upload_inline_image(db, data=data, filename=name, mime=mime)
            )
        html = wechat_article.render_html(
            snapshot.get("body") or "",
            inline_urls,
            studio_options=snapshot.get("studioOptions"),
        )
        article = wechat_article.build_article(
            title=snapshot.get("title") or "",
            html=html,
            thumb_media_id=thumb["mediaId"],
            digest=snapshot.get("digest") or "",
            author=snapshot.get("author") or "",
            content_source_url=snapshot.get("contentSourceUrl") or "",
            need_open_comment=1 if snapshot.get("needOpenComment") else 0,
            only_fans_can_comment=1 if snapshot.get("onlyFansCanComment") else 0,
        )
        # Once draft/add is in flight a network failure may mean remote success.
        # Never auto-replay this non-idempotent call after an ambiguous response.
        try:
            media_id = connector.add_draft(db, article=article)
        except WeChatMPError as exc:
            if exc.code in {"network_error", "provider_error", "invalid_response"}:
                raise JobFailure("draft_result_unknown", "微信草稿请求结果未知，请先到公众号草稿箱核实，勿重复推送") from exc
            raise
        except Exception as exc:
            raise JobFailure("draft_result_unknown", "微信草稿请求结果未知，请先到公众号草稿箱核实，勿重复推送") from exc
    except WeChatMPError as exc:
        raise JobFailure(exc.code, exc.message, False) from exc
    except wechat_article.ArticleError as exc:
        raise JobFailure("invalid_image", str(exc)) from exc

    pushed_at = _utcnow()
    publish_job.remote_content_id = media_id
    publish_state.apply_transition(
        publish_job, publish_state.SUCCEEDED, actor="system", note="草稿推送成功"
    )
    publish_job.payload_snapshot = {
        **snapshot,
        "draftMediaId": media_id,
        "thumbMediaId": thumb["mediaId"],
        "inlineImages": len(inline_urls),
        "pushedAt": pushed_at.isoformat(),
    }
    db.add(
        models.PublishRecord(
            publish_job_id=publish_job.id,
            platform=publish_job.platform,
            remote_content_id=media_id,
            published_at=None,
            permalink=None,
            result_status="draft_created",
        )
    )
    db.commit()
    return {
        "draftMediaId": media_id,
        "thumbMediaId": thumb["mediaId"],
        "inlineImages": len(inline_urls),
        "target": "draft",
    }

# 队列 → handler。放在模块末尾：handler 函数都定义完再建表（调用期才查表，
# 前向引用没问题）；测试用 monkeypatch.setitem 注入测试队列的假 handler。
QUEUE_HANDLERS = {
    "ai-image": _handle_ai_image,
    "image-processing": _handle_image_processing,
    "platform-sync": _handle_platform_sync,
    "platform-publish": _handle_platform_publish,
    "novel": _handle_novel,
    "user-script": _handle_user_script,
}

