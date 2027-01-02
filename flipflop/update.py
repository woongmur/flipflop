"""Self-update: pull the latest FLIPFLOP without reflashing the USB.

The running code lives as the ``flipflop`` package under INSTALL (``/opt/flipflop``).
A shallow git checkout is kept at ``INSTALL/.src``; an update fetches the configured
branch there, smoke-imports it in a clean interpreter, then swaps the new package
over the old one and records the deployed commit in ``flipflop/.commit``.

Everything is driven by the git CLI and the standard library only. Paths and the
remote are overridable by environment variables (used by the tests):

    FLIPFLOP_INSTALL       parent dir that holds the ``flipflop`` package
    FLIPFLOP_UPDATE_CONF   KEY=VALUE config file (REPO/BRANCH/AUTO)
    FLIPFLOP_REPO          remote URL override
    FLIPFLOP_BRANCH        branch override
    FLIPFLOP_TOKEN         access token for a private repo (or a token file)
    FLIPFLOP_TOKEN_FILE    path to a file holding the token

Config file (``/etc/flipflop/update.conf``) example:

    REPO=https://github.com/woongmur/flipflop.git
    BRANCH=claude/hopeful-newton-i0zc7n
    AUTO=0                 # 1 = the daily timer also installs updates
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

DEFAULT_REPO = "https://github.com/woongmur/flipflop.git"
DEFAULT_BRANCH = "claude/hopeful-newton-i0zc7n"
_RESTART_UNITS = ("flipflop-dash-server", "flipflop-console", "flipflop-shell")


class UpdateError(Exception):
    """An update could not be checked or applied; the message says why."""


def _install() -> Path:
    return Path(os.environ.get("FLIPFLOP_INSTALL", "/opt/flipflop"))


def _src() -> Path:
    return _install() / ".src"


def _conf_path() -> Path:
    return Path(os.environ.get("FLIPFLOP_UPDATE_CONF", "/etc/flipflop/update.conf"))


def _token_path() -> Path:
    return Path(os.environ.get("FLIPFLOP_TOKEN_FILE", "/etc/flipflop/token"))


def config() -> dict:
    """Merge baked defaults, the config file, and environment overrides."""
    conf = {"REPO": DEFAULT_REPO, "BRANCH": DEFAULT_BRANCH, "AUTO": "0"}
    path = _conf_path()
    if path.exists():
        try:
            for line in path.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                conf[key.strip().upper()] = val.strip().strip('"').strip("'")
        except OSError:
            pass
    conf["REPO"] = os.environ.get("FLIPFLOP_REPO", conf["REPO"])
    conf["BRANCH"] = os.environ.get("FLIPFLOP_BRANCH", conf["BRANCH"])
    return conf


def auto_on(conf: dict | None = None) -> bool:
    conf = conf or config()
    return str(conf.get("AUTO", "0")).lower() in ("1", "true", "yes", "on")


def _token() -> str:
    tok = os.environ.get("FLIPFLOP_TOKEN", "")
    if not tok and _token_path().exists():
        try:
            tok = _token_path().read_text().strip()
        except OSError:
            tok = ""
    return tok


def _auth_url(repo: str) -> str:
    """Inject a token into an https remote for a private repo, if one is set."""
    tok = _token()
    if tok and repo.startswith("https://"):
        rest = repo.split("://", 1)[1]
        if "@" not in rest.split("/", 1)[0]:          # not already carrying creds
            return f"https://x-access-token:{tok}@{rest}"
    return repo


def _git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    if not shutil.which("git"):
        raise UpdateError("git이 없습니다 (이미지에 git 미포함)")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    res = subprocess.run(["git", *args], cwd=None if cwd is None else str(cwd),
                         env=env, text=True, capture_output=True)
    if check and res.returncode != 0:
        msg = (res.stderr or res.stdout).strip() or "git 명령 실패"
        raise UpdateError(_scrub(msg))
    return res.stdout.strip()


def _scrub(text: str) -> str:
    """Never surface a token that git may have echoed in a URL."""
    return re.sub(r"x-access-token:[^@\s]+@", "x-access-token:***@", text)


def installed_version() -> str:
    init = _install() / "flipflop" / "__init__.py"
    try:
        match = re.search(r'__version__\s*=\s*["\']([^"\']+)', init.read_text())
        return match.group(1) if match else "?"
    except OSError:
        return "?"


def deployed_commit() -> str:
    try:
        return (_install() / "flipflop" / ".commit").read_text().strip()
    except OSError:
        return ""


def latest_commit(conf: dict | None = None) -> str:
    conf = conf or config()
    out = _git("ls-remote", _auth_url(conf["REPO"]), conf["BRANCH"])
    if not out:
        raise UpdateError(f"원격에서 브랜치를 찾지 못했습니다: {conf['BRANCH']}")
    return out.split()[0]


def check(conf: dict | None = None) -> dict:
    """Ask the remote what the latest commit is and whether we are behind."""
    conf = conf or config()
    deployed = deployed_commit()
    latest = latest_commit(conf)
    return {"version": installed_version(), "deployed": deployed, "latest": latest,
            "branch": conf["BRANCH"], "update": bool(latest) and latest != deployed}


def _sync_src(conf: dict) -> str:
    src, url, branch = _src(), _auth_url(conf["REPO"]), conf["BRANCH"]
    if (src / ".git").is_dir():
        _git("remote", "set-url", "origin", url, cwd=src, check=False)
        _git("fetch", "--depth", "1", "origin", branch, cwd=src)
        _git("checkout", "-q", "-B", branch, "FETCH_HEAD", cwd=src)
    else:
        shutil.rmtree(src, ignore_errors=True)
        src.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", "--depth", "1", "-b", branch, url, str(src))
    return _git("rev-parse", "HEAD", cwd=src)


def apply(conf: dict | None = None, log=lambda _s: None) -> dict:
    """Fetch, verify and install the latest package, then restart services."""
    conf = conf or config()
    before = deployed_commit()
    log("소스 받는 중…")
    sha = _sync_src(conf)
    newpkg = _src() / "flipflop"
    if not (newpkg / "__init__.py").exists():
        raise UpdateError("받은 소스에 flipflop 패키지가 없습니다")

    log("새 코드 검증 중…")
    # Import the fetched package in a clean interpreter from a neutral cwd (so the
    # current working dir cannot shadow it) with the new source on PYTHONPATH.
    neutral = _src().parent / ".verify"
    neutral.mkdir(parents=True, exist_ok=True)
    smoke = subprocess.run(
        ["python3", "-c", "import flipflop, flipflop.device, flipflop.cli"],
        cwd=str(neutral), env=dict(os.environ, PYTHONPATH=str(_src())),
        text=True, capture_output=True)
    shutil.rmtree(neutral, ignore_errors=True)
    if smoke.returncode != 0:
        tail = (smoke.stderr.strip().splitlines() or ["?"])[-1]
        raise UpdateError("새 코드 임포트 실패: " + tail)

    inst = _install()
    current, stage, old = inst / "flipflop", inst / ".flipflop.new", inst / ".flipflop.old"
    log("교체 중…")
    shutil.rmtree(stage, ignore_errors=True)
    shutil.copytree(newpkg, stage, ignore=shutil.ignore_patterns("__pycache__"))
    (stage / ".commit").write_text(sha + "\n")
    shutil.rmtree(old, ignore_errors=True)
    if current.exists():
        os.replace(current, old)
    os.replace(stage, current)
    shutil.rmtree(old, ignore_errors=True)

    version = installed_version()
    log(f"설치 완료: {version}")
    _restart(log)
    return {"from": before, "to": sha, "version": version}


def _restart(log=lambda _s: None) -> None:
    """Best effort: bounce long-running units so the new code is live."""
    if not shutil.which("systemctl"):
        return
    for unit in _RESTART_UNITS:
        subprocess.run(["systemctl", "restart", unit], capture_output=True)
