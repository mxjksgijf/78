import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.error
import urllib.request
import yt_dlp

os.makedirs("downloads", exist_ok=True)

def cleanup_downloads(folder="downloads", max_files=5, max_age_seconds=3600, keep_paths=None):
    """پاک‌سازی خودکار فایل‌های قدیمی پوشه downloads برای خالی ماندن حافظه سرور."""
    if not os.path.isdir(folder):
        return 0
    keep = {os.path.abspath(p) for p in (keep_paths or []) if p}
    now = time.time()
    files = []
    removed = 0

    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        abs_path = os.path.abspath(path)
        if abs_path in keep:
            continue
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if max_age_seconds and (now - mtime) > max_age_seconds:
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass
        else:
            files.append((mtime, path))

    # اگر تعداد فایل‌های باقی‌مانده از max_files بیشتر بود، قدیمی‌ترین‌ها را حذف کن
    if max_files is not None and len(files) > max_files:
        files.sort(key=lambda x: x[0])
        for _, path in files[: len(files) - max_files]:
            try:
                os.remove(path)
                removed += 1
            except OSError:
                pass

    if removed:
        print(f"[Cleanup] Removed {removed} old file(s) from {folder}/", flush=True)
    return removed

COOKIES_FILE = "cookies.txt"


def _ensure_cookies_file():
    """ساخت فایل cookies.txt از روی متغیر محیطی Railway (COOKIES_TXT)"""
    env_cookies = (
        os.getenv("COOKIES_TXT")
        or os.getenv("YOUTUBE_COOKIES")
        or os.getenv("COOKIES")
        or ""
    ).strip()
    if env_cookies and not (os.path.exists(COOKIES_FILE) and os.path.getsize(COOKIES_FILE) > 0):
        with open(COOKIES_FILE, "w", encoding="utf-8") as f:
            f.write(env_cookies + "\n")


def _base_ydl_opts(use_cookies=True, player_clients=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "noprogress": True,
        "source_address": "0.0.0.0",
        "geo_bypass": True,
        "retries": 2,
        "fragment_retries": 2,
        "file_access_retries": 1,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    extractor_args = {}
    if player_clients:
        extractor_args["youtube"] = {
            "player_client": player_clients
        }

    pot_url = os.getenv("POT_SERVER_URL", "").strip()
    if pot_url:
        print(f"[DEBUG POT] POT_SERVER_URL loaded: {pot_url}", flush=True)
        extractor_args["youtubepot-bgutilhttp"] = {
            "base_url": [pot_url]
        }
    else:
        print("[DEBUG POT] POT_SERVER_URL is EMPTY or NOT SET!", flush=True)

    if extractor_args:
        opts["extractor_args"] = extractor_args
        print(f"[DEBUG POT] extractor_args = {extractor_args}", flush=True)

    if use_cookies:
        _ensure_cookies_file()
        if os.path.exists(COOKIES_FILE) and os.path.getsize(COOKIES_FILE) > 0:
            opts["cookiefile"] = COOKIES_FILE
    return opts


def convert_video_to_mp3(video_path, mp3_path=None, bitrate="128k"):
    """تبدیل سبک و استاندارد فایل صوتی برای ویس‌چت (رفع خش و قطع و وصلی)"""
    if not mp3_path:
        base, _ = os.path.splitext(video_path)
        mp3_path = f"{base}.mp3"

    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-vn",
        "-af", "alimiter=limit=0.95",
        "-ab", str(bitrate),
        "-ar", "48000",
        "-ac", "2",
        mp3_path,
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return mp3_path


def search_deezer_music(query, max_results=5):
    """جست‌وجوی آهنگ با Deezer API (رایگان و بدون نیاز به API Key)."""
    results =
