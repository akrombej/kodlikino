#!/usr/bin/env python3
"""One-command Termux launcher: select a free port, create a Cloudflare quick
 tunnel, persist PORT/APP_URL, then start FastAPI + Telegram bot on that port.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
RUNTIME = ROOT / "data" / "runtime"
CF_LOG = RUNTIME / "cloudflared.log"
WEB_LOG = RUNTIME / "server.log"
TUNNEL_RE = re.compile(r"https://[A-Za-z0-9-]+\.trycloudflare\.com")


def load_project_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE, override=True)
    except Exception:
        pass


def update_env(port: int, app_url: str) -> None:
    """Change only PORT and APP_URL, leaving tokens/keys/comments untouched."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    updates = {"PORT": str(port), "APP_URL": app_url}
    seen: set[str] = set()
    output: list[str] = []
    for line in lines:
        match = re.match(r"^\s*(PORT|APP_URL)\s*=", line)
        if match:
            key = match.group(1)
            if key not in seen:
                output.append(f"{key}={updates[key]}")
                seen.add(key)
            continue
        output.append(line)
    if output and output[-1].strip():
        output.append("")
    for key in ("PORT", "APP_URL"):
        if key not in seen:
            output.append(f"{key}={updates[key]}")
    tmp = ENV_FILE.with_name(".env.runtime.tmp")
    tmp.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    old_mode = (ENV_FILE.stat().st_mode & 0o777) if ENV_FILE.exists() else 0o600
    os.replace(tmp, ENV_FILE)
    try:
        os.chmod(ENV_FILE, old_mode)
    except OSError:
        pass


def candidate_ports() -> list[int]:
    # First fallback is 8080 -> 8090, then 8190, 8290 ... (100 candidates).
    return [8080, 8090] + [8190 + 100 * i for i in range(98)]


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def find_cloudflared() -> str | None:
    found = shutil.which("cloudflared")
    if found:
        return found
    prefix = Path(os.environ.get("PREFIX", "/data/data/com.termux/files/usr"))
    for candidate in (prefix / "bin" / "cloudflared", Path.home() / "bin" / "cloudflared",
                      Path("/data/data/com.termux/files/usr/bin/cloudflared")):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def wait_for_tunnel(proc: subprocess.Popen, timeout: int = 60) -> str | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return None
        try:
            contents = CF_LOG.read_text(encoding="utf-8", errors="replace")
        except OSError:
            contents = ""
        matches = TUNNEL_RE.findall(contents)
        if matches:
            return matches[-1].rstrip("/")
        time.sleep(0.5)
    return None


def wait_for_public_health(public_url: str, timeout: int = 60) -> bool:
    url = public_url.rstrip("/") + "/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                body = response.read().replace(b" ", b"")
                if response.status == 200 and b'"ok":true' in body:
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


def wait_for_health(proc: subprocess.Popen, port: int, timeout: int = 60) -> bool:
    url = f"http://127.0.0.1:{port}/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                body = response.read().replace(b" ", b"")
                if response.status == 200 and b'"ok":true' in body:
                    return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def stop_process(proc: subprocess.Popen | None, label: str) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            print(f"Ogohlantirish: {label} jarayonini to‘xtatib bo‘lmadi.", flush=True)


def tail(path: Path, count: int = 35) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-count:])
    except OSError:
        return "(log mavjud emas)"


def main() -> int:
    os.chdir(ROOT)
    load_project_env()
    RUNTIME.mkdir(parents=True, exist_ok=True)

    if not ENV_FILE.exists():
        print("XATO: .env topilmadi. Avval .env.example nusxasini .env qiling va Telegram sozlamalarini kiriting.", flush=True)
        return 2
    if not os.getenv("BOT_TOKEN"):
        print("XATO: .env ichida BOT_TOKEN yo‘q.", flush=True)
        return 2

    cloudflared = find_cloudflared()
    if not cloudflared:
        print("XATO: cloudflared topilmadi. Termux’da cloudflared o‘rnating; keyingi safar faqat `bash start.sh` kifoya.", flush=True)
        return 2

    selected_port = None
    for port in candidate_ports():
        if port_is_free(port):
            selected_port = port
            break
        print(f"Port {port} band — keyingisini tekshiryapman...", flush=True)
    if selected_port is None:
        print("XATO: 100 ta port tekshirildi, bo‘sh port topilmadi.", flush=True)
        return 2

    print(f"Bo‘sh port tanlandi: {selected_port}", flush=True)
    CF_LOG.write_text("", encoding="utf-8")
    tunnel = None
    server = None
    try:
        with CF_LOG.open("w", encoding="utf-8") as log_file:
            tunnel = subprocess.Popen(
                [cloudflared, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{selected_port}"],
                cwd=ROOT, stdout=log_file, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, close_fds=True,
            )
        print("Cloudflare HTTPS tunnel yaratilmoqda...", flush=True)
        public_url = wait_for_tunnel(tunnel, timeout=60)
        if not public_url:
            print("XATO: Cloudflare tunnel HTTPS manzilini qaytarmadi. cloudflared.log:", flush=True)
            print(tail(CF_LOG), flush=True)
            return 3

        # Persist before importing app.main/app.bot, so Telegram buttons get
        # the current Cloudflare HTTPS URL and the same selected origin port.
        update_env(selected_port, public_url)
        env = os.environ.copy()
        env["PORT"] = str(selected_port)
        env["APP_URL"] = public_url
        print(f"Cloudflare manzili: {public_url}", flush=True)
        print(".env ichidagi APP_URL va PORT avtomatik yangilandi.", flush=True)

        with WEB_LOG.open("w", encoding="utf-8") as log_file:
            server = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(selected_port)],
                cwd=ROOT, env=env, stdout=log_file, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, close_fds=True,
            )
        print("FastAPI va Telegram bot ishga tushmoqda...", flush=True)
        if not wait_for_health(server, selected_port, timeout=60):
            print("XATO: Web server /health tekshiruvidan o‘tmadi. server.log:", flush=True)
            print(tail(WEB_LOG), flush=True)
            return 4

        print("Cloudflare orqali tashqi HTTPS /health tekshiruvi...", flush=True)
        if not wait_for_public_health(public_url, timeout=60):
            print("XATO: lokal server ishlayapti, lekin Cloudflare HTTPS manzili javob bermadi.", flush=True)
            print(tail(CF_LOG), flush=True)
            return 7

        print("\n✅ Reklama Manager ishga tushdi.", flush=True)
        print(f"   Port: {selected_port}", flush=True)
        print(f"   Web App: {public_url}", flush=True)
        print("   Bot tugmasi uchun APP_URL avtomatik yozildi.", flush=True)
        print(f"   Loglar: {WEB_LOG} | {CF_LOG}", flush=True)
        print("To‘xtatish: Ctrl+C\n", flush=True)

        while True:
            if server.poll() is not None:
                print("XATO: Web server to‘xtadi. Oxirgi loglar:", flush=True)
                print(tail(WEB_LOG), flush=True)
                return 5
            if tunnel.poll() is not None:
                print("XATO: Cloudflare tunnel uzildi. Oxirgi loglar:", flush=True)
                print(tail(CF_LOG), flush=True)
                return 6
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nTo‘xtatilmoqda...", flush=True)
        return 0
    finally:
        stop_process(server, "FastAPI")
        stop_process(tunnel, "Cloudflare tunnel")


if __name__ == "__main__":
    raise SystemExit(main())
