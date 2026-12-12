"""Static config from .env. Runtime-tunable settings live in the DB (see db.py)."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _ids(raw: str) -> list[int]:
    return [int(x) for x in raw.replace(" ", "").split(",") if x]


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: list[int]
    # Portals auth: either a ready "tma ..." token, or api_id/api_hash for auto-refresh
    portals_auth: str
    mrkt_token: str
    tg_api_id: int | None
    tg_api_hash: str
    tg_session: str
    tg_session_string: str   # optional pyrogram session string instead of a .session file
    tg_device: dict          # device params to match the original client of the session
    db_path: str


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "")
    admins = _ids(os.getenv("ADMIN_IDS", ""))
    if not token or not admins:
        raise SystemExit("В .env нужно указать BOT_TOKEN и ADMIN_IDS")
    api_id = os.getenv("TG_API_ID")
    cfg = Config(
        bot_token=token,
        admin_ids=admins,
        portals_auth=os.getenv("PORTALS_AUTH", "").strip(),
        mrkt_token=os.getenv("MRKT_TOKEN", "").strip(),
        tg_api_id=int(api_id) if api_id else None,
        tg_api_hash=os.getenv("TG_API_HASH", ""),
        tg_session=os.getenv("TG_SESSION", "portals_account"),
        tg_session_string=os.getenv("TG_SESSION_STRING", "").strip(),
        tg_device={k: v for k, v in {
            "device_model": os.getenv("TG_DEVICE"),
            "system_version": os.getenv("TG_SYSTEM"),
            "app_version": os.getenv("TG_APP_VERSION"),
            "lang_code": os.getenv("TG_LANG"),
        }.items() if v},
        db_path=os.getenv("DB_PATH", "data.db"),
    )
    # Portals auth is optional: public search works without it (checked 2026-12-01)
    return cfg
