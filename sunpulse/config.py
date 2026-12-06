"""配置加载模块：支持环境变量与 .env 文件，零配置即可开箱运行。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    """轻量解析 .env 文件（不依赖 python-dotenv），仅填充未在环境中设置的变量。"""
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def _split_csv(val: str) -> list[str]:
    return [item.strip() for item in val.split(",") if item.strip()]


@dataclass
class Settings:
    db_path: Path = Path("data/sunpulse.db")
    output_dir: Path = Path("docs")

    # LLM 配置（OpenAI 兼容接口）
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_max_items_per_run: int = 12

    # X (Twitter) 采集配置
    x_username: str = "justinsuntron"
    x_bearer_token: str = ""
    rsshub_base_urls: list[str] = field(
        default_factory=lambda: [
            "https://rsshub.app",
            "https://rsshub.rssforever.com",
        ]
    )
    nitter_base_urls: list[str] = field(
        default_factory=lambda: [
            "https://xcancel.com",
            "https://nitter.poast.org",
        ]
    )

    # YouTube 访谈/AMA 采集配置
    youtube_fetch_transcript: bool = True
    youtube_channel_ids: list[str] = field(
        default_factory=lambda: [
            "UC5OPOGRq02iHzg2pmZs66aQ",  # TRON DAO Official
        ]
    )

    # 网络与推送
    http_timeout: int = 12
    webhook_url: str = ""

    @property
    def has_llm(self) -> bool:
        return bool(self.llm_api_key.strip())

    @classmethod
    def load(cls, base_dir: Path | None = None) -> "Settings":
        root = base_dir or Path.cwd()
        _load_dotenv(root / ".env")

        db_raw = os.getenv("SUNPULSE_DB_PATH", "data/sunpulse.db")
        out_raw = os.getenv("SUNPULSE_OUTPUT_DIR", "docs")

        db_path = Path(db_raw)
        if not db_path.is_absolute():
            db_path = root / db_path

        output_dir = Path(out_raw)
        if not output_dir.is_absolute():
            output_dir = root / output_dir

        # 自动识别常见厂商环境变量（LLM_API_KEY / DEEPSEEK_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY）
        llm_key = os.getenv("LLM_API_KEY", "").strip()
        llm_base = os.getenv("LLM_BASE_URL", "").strip()
        llm_model = os.getenv("LLM_MODEL", "").strip()

        if not llm_key:
            if os.getenv("DEEPSEEK_API_KEY", "").strip():
                llm_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
                llm_base = llm_base or "https://api.deepseek.com/v1"
                llm_model = llm_model or "deepseek-chat"
            elif os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip():
                llm_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
                llm_base = llm_base or "https://generativelanguage.googleapis.com/v1beta/openai"
                llm_model = llm_model or "gemini-2.5-flash"
            elif os.getenv("OPENAI_API_KEY", "").strip():
                llm_key = os.getenv("OPENAI_API_KEY", "").strip()
                llm_base = llm_base or "https://api.openai.com/v1"
                llm_model = llm_model or "gpt-4o-mini"

        llm_base = (llm_base or "https://api.openai.com/v1").rstrip("/")
        llm_model = llm_model or "gpt-4o-mini"

        return cls(
            db_path=db_path,
            output_dir=output_dir,
            llm_api_key=llm_key,
            llm_base_url=llm_base,
            llm_model=llm_model,
            llm_max_items_per_run=int(os.getenv("LLM_MAX_ITEMS_PER_RUN", "12")),
            x_username=os.getenv("X_USERNAME", "justinsuntron").lstrip("@").strip(),
            x_bearer_token=os.getenv("X_BEARER_TOKEN", "").strip(),
            rsshub_base_urls=_split_csv(
                os.getenv("RSSHUB_BASE_URLS", "https://rsshub.app,https://rsshub.rssforever.com")
            ),
            nitter_base_urls=_split_csv(
                os.getenv("NITTER_BASE_URLS", "https://xcancel.com,https://nitter.poast.org")
            ),
            youtube_fetch_transcript=os.getenv("YOUTUBE_FETCH_TRANSCRIPT", "true").lower()
            in {"1", "true", "yes", "on"},
            youtube_channel_ids=_split_csv(
                os.getenv("YOUTUBE_CHANNEL_IDS", "UC5OPOGRq02iHzg2pmZs66aQ")
            ),
            http_timeout=int(os.getenv("HTTP_TIMEOUT", "12")),
            webhook_url=os.getenv("WEBHOOK_URL", "").strip(),
        )
