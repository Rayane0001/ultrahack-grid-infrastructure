"""O4: secret scan, run with the suite before every push and in CI. No tracked file holds a key pattern or any value
of the local .env."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
PATTERNS = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|nvapi-[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                      r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xox[abp]-[A-Za-z0-9-]{20,}")
SECRET_NAME = re.compile(r"KEY|SECRET|PASSWORD|TOKEN", re.I)  # PUBLIC_URL and the like are not secrets


def tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                         check=True).stdout
    return [ROOT / f for f in out.split("\0") if f and (ROOT / f).is_file()]


def test_no_secret_in_tracked_files():
    env = ROOT / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    pairs = [line.split("=", 1) for line in lines if "=" in line]
    values = [v.strip().strip("\"'") for k, v in pairs if SECRET_NAME.search(k) and len(v.strip()) >= 8]
    found = []
    for f in tracked():
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary: fixtures and fonts
        found += [f"{f.relative_to(ROOT)}: key pattern" for _ in PATTERNS.finditer(text)]
        found += [f"{f.relative_to(ROOT)}: a value of .env" for v in values if v in text]
    assert not found, found


def test_env_is_ignored():
    assert subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT).returncode == 0
