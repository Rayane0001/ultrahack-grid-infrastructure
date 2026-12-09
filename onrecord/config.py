"""Settings from the environment and `.env`. A missing secret disables its feature; /health lists it."""
import os
from pathlib import Path

FEATURES = {  # feature: env vars it needs
    "model": ["ONRECORD_LLM"],
    "entsoe": ["ENTSOE_TOKEN"],
    "mail": ["MAIL_ADDRESS", "MAIL_PASSWORD", "MAIL_IMAP_HOST", "MAIL_SMTP_HOST"],
    "teams": ["CLIENT_ID", "CLIENT_SECRET", "TENANT_ID"],
    "web_link": ["PUBLIC_URL", "QR_SECRET"],
    "team": ["TEAM_EMAIL", "MAIL_ADDRESS", "MAIL_PASSWORD", "MAIL_SMTP_HOST"],  # late-source notices (O6)
}


def load_env(path: str = ".env") -> None:
    p = Path(path)
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def get(name: str) -> str:
    """A required setting: fail loudly when absent."""
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not configured (set it in .env)")
    return value


def missing() -> dict[str, list[str]]:
    return {f: [v for v in vs if not os.environ.get(v)] for f, vs in FEATURES.items()
            if any(not os.environ.get(v) for v in vs)}


load_env()
