from functools import lru_cache
import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BASE_DIR / ".env"

_DEV_SECRETS = {"dev-only-change-me", "please-change-me", "change-me", "test-secret"}


def _load_env_file() -> None:
    """把 .env 同步进 os.environ，让所有模块读到同一份配置。

    pydantic-settings 的 env_file 只填充 Settings 对象，不会写入 os.environ；
    而 image_provider / queue / connectors 等模块直接用 os.getenv 读
    IMAGE_PROVIDER_*、REDIS_URL、PLATFORM_*。若不注入，`.env` 里这些键会被静默忽略。
    外部注入的真实环境变量优先：只补 os.environ 里尚不存在的键。
    """
    if not ENV_FILE.is_file():
        return
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ[key] = value


_load_env_file()


class Settings(BaseSettings):
    """运行时配置。默认使用本地 SQLite，生产通过环境变量切换 PostgreSQL。"""

    model_config = SettingsConfigDict(env_file=str(ENV_FILE), extra="ignore")

    app_name: str = "hanyue-workspace-api"
    api_prefix: str = "/api/v1"
    environment: str = "development"
    secret_key: str = "dev-only-change-me"
    token_ttl_seconds: int = 60 * 60 * 24 * 7
    allow_dev_login: bool = True
    # 邮箱密码注册：默认关闭。仅当库里还没有任何密码账号时例外（首个账号 bootstrap，
    # 否则新部署永远进不去）。多人自用/内网想开放注册时设为 true。
    allow_registration: bool = False
    # ── RBAC ───────────────────────────────────────────────────────────
    # 首个注册用户自动成为超级管理员。新库需要一个能进后台的人；
    # 公网部署若走邀请制，可设为 false 后由人工在库里授予。
    bootstrap_first_user_superadmin: bool = True
    # 密码策略与登录爆破防护
    password_min_length: int = 8
    auth_lock_threshold: int = 5  # 连续失败达到该次数即锁定
    auth_lock_minutes: int = 15  # 锁定时长
    database_url: str = f"sqlite:///{(BASE_DIR / 'hanyue.db').as_posix()}"
    # ── Schema 自动同步（core/db.py::_sync_schema_from_models）────────
    # 模型与库内结构的破坏性差异（改列名 / 删列 / VARCHAR↔TEXT 类型对齐）是否
    # 自动处理。删列与改名前会把旧值归档进 _schema_archive 表（含主键定位，可人工
    # 恢复）；类型收窄失败时跳过不阻塞启动。false 时只做加列/加索引。
    db_auto_destructive_ddl: bool = True
    storage_dir: Path = BASE_DIR / "storage"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # 任务租约：running 超过该秒数仍未推进即视为进程崩溃，启动时回收。
    # 判活看 started_at——长任务须自行周期心跳刷新。
    job_lease_seconds: int = 300
    # 批量生图同一批次最多同时执行的任务数。其余成员排队，前一个落定后按序补投；
    # 避免一个 12 页批次同时打满供应商配额和线程池。可用 IMAGE_BATCH_CONCURRENCY 覆盖。
    image_batch_concurrency: int = 2
    # ── 定时任务（docs/scheduled-tasks.md §8）──────────────────────────
    # 总开关。false 时完全不装载调度器，接口与表照常存在，用于排障。
    scheduler_enabled: bool = True
    # 错过触发点的宽限秒数（默认值，单个任务可覆盖）：超过即丢弃本次，记 missed。
    scheduler_misfire_grace: int = 300
    # 连续失败达到该次数自动暂停任务；0 表示不自动暂停。
    scheduler_max_consecutive_failures: int = 3
    # system 任务（如拉热点）的写权限：dev=仅开发态可经接口改 / any=任何登录用户 /
    # never=一律只读，由 seed 维护。users 表没有角色字段，所以不用虚构管理员角色。
    scheduler_system_write: str = "dev"
    # 单次上传硬上限（即使不带签名上传会话也生效）
    max_upload_bytes: int = 20 * 1024 * 1024
    # 运行日志：级别、落盘目录（留空则 storage/logs）、单文件上限与保留份数
    log_level: str = "INFO"
    log_dir: Path | None = None
    log_max_bytes: int = 10 * 1024 * 1024
    log_backup_count: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"production", "prod"}


def assert_safe_configuration(settings: Settings) -> None:
    """生产启动门禁：宁可拒绝启动，也不带着可预测密钥或任意登录入口上线。"""
    if not settings.is_production:
        return
    problems: list[str] = []
    if len(settings.secret_key) < 32 or settings.secret_key in _DEV_SECRETS:
        problems.append("SECRET_KEY 必须是至少 32 字符的随机值")
    if settings.allow_dev_login:
        problems.append("ALLOW_DEV_LOGIN 必须为 false（禁止任意 subject 换 token）")
    if settings.database_url.startswith("sqlite"):
        problems.append("生产环境必须使用 PostgreSQL，不能沿用 SQLite")
    if problems:
        raise RuntimeError("生产配置不安全，已拒绝启动：" + "；".join(problems))


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    assert_safe_configuration(settings)
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    return settings
