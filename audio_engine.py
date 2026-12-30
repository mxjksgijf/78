import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
import yt_dlp

os.makedirs("downloads", exist_ok=True)

COOKIES_FILE = "cookies.txt"


def _ensure_cookies_file():
    """ساخت فایل cookies.txt از روی متغیر محیطی Render (COOKIES_TXT)"""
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
        "retries": 5,
        "fragment_retries": 5,
        "file_access_retries": 3,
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
    results = []
    try:
        url = (
            f"https://api.deezer.com/search?"
            f"q={urllib.parse.quote(query)}&limit={max_results}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))

        items = data.get("data") or []
        for item in items[:max_results]:
            title = (item.get("title") or "").strip()
            artist = ((item.get("artist") or {}).get("name") or "").strip()
            full_title = f"{artist} - {title}".strip(" -") if artist else (title or query)
            link = item.get("link") or item.get("preview") or ""
            duration = int(item.get("duration") or 0)
            if link:
                results.append({
                    "id": len(results) + 1,
                    "title": full_title,
                    "url": link,
                    "duration": duration,
                    "source": "Deezer",
                    "preview": item.get("preview") or "",
                })
    except Exception as e:
        print(f"Deezer Search Error: {e}", flush=True)
    return results


def search_itunes_music(query, max_results=5):
    """جست‌وجوی آهنگ با iTunes Search API (رایگان و بدون نیاز به API Key)."""
    results = []
    try:
        url = (
            f"https://itunes.apple.com/search?"
            f"term={urllib.parse.quote(query)}&entity=song&limit={max_results}"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))

        items = data.get("results") or []
        for item in items[:max_results]:
            title = (item.get("trackName") or "").strip()
            artist = (item.get("artistName") or "").strip()
            full_title = f"{artist} - {title}".strip(" -") if artist else (title or query)
            link = item.get("trackViewUrl") or item.get("previewUrl") or ""
            duration = int((item.get("trackTimeMillis") or 0) / 1000)
            if link:
                results.append({
                    "id": len(results) + 1,
                    "title": full_title,
                    "url": link,
                    "duration": duration,
                    "source": "iTunes",
                    "preview": item.get("previewUrl") or "",
                })
    except Exception as e:
        print(f"iTunes Search Error: {e}", flush=True)
    return results


def search_musicbrainz_music(query, max_results=5):
    """جست‌وجوی آهنگ با MusicBrainz API (رایگان، متن‌باز و بدون نیاز به API Key)."""
    results = []
    try:
        url = (
            f"https://musicbrainz.org/ws/2/recording/?"
            f"query={urllib.parse.quote(query)}&limit={max_results}&fmt=json"
        )
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "RubikaMusicBot/1.0 (https://github.com/example/musicbot)"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))

        items = data.get("recordings") or []
        for item in items[:max_results]:
            title = (item.get("title") or "").strip()
            artist_credits = item.get("artist-credit") or []
            artist = ""
            if artist_credits and isinstance(artist_credits[0], dict):
                artist = (artist_credits[0].get("name") or "").strip()
            full_title = f"{artist} - {title}".strip(" -") if artist else (title or query)
            mbid = item.get("id") or ""
            link = f"https://musicbrainz.org/recording/{mbid}" if mbid else ""
            duration = int((item.get("length") or 0) / 1000)
            if full_title:
                results.append({
                    "id": len(results) + 1,
                    "title": full_title,
                    "url": link,
                    "duration": duration,
                    "source": "MusicBrainz",
                    "preview": "",
                })
    except Exception as e:
        print(f"MusicBrainz Search Error: {e}", flush=True)
    return results


def google_search_music(query, max_results=5):
    """دستور سرچ:
    1) جست‌وجو با Deezer API (بدون نیاز به API Key و بدون محدودیت دیتاسنتر)
    2) Fallback به iTunes Search API
    3) Fallback به MusicBrainz API
    """
    results = search_deezer_music(query, max_results=max_results)
    if results:
        print(f"Search OK via Deezer: {len(results)} results", flush=True)
        return results

    results = search_itunes_music(query, max_results=max_results)
    if results:
        print(f"Search OK via iTunes: {len(results)} results", flush=True)
        return results

    results = search_musicbrainz_music(query, max_results=max_results)
    if results:
        print(f"Search OK via MusicBrainz: {len(results)} results", flush=True)
        return results

    print("Deezer, iTunes & MusicBrainz returned no results.", flush=True)
    return []


# ---------------- GFw API (Spotify & YouTube) ----------------
GFW_SPOTIFY_BASE = os.getenv("GFW_SPOTIFY_BASE", "https://api.gfwdev.ir/v1/spotify").strip().rstrip("/")
GFW_YT_BASE = os.getenv("GFW_YT_BASE", "http://api.gfwdev.ir").strip().rstrip("/")


def _get_gfw_spotify_key():
    return (
        os.getenv("GFW_SPOTIFY_API_KEY")
        or os.getenv("GFW_API_KEY")
        or ""
    ).strip()


def _get_gfw_yt_key():
    return (
        os.getenv("GFW_YOUTUBE_API_KEY")
        or os.getenv("GFW_YT_API_KEY")
        or os.getenv("GFW_API_KEY")
        or ""
    ).strip()


def _http_get_json(url, headers=None, timeout=25):
    req_headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _download_binary(url, dest_path, headers=None, timeout=90):
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as out_f:
        out_f.write(resp.read())
    return os.path.exists(dest_path) and os.path.getsize(dest_path) > 1024


def _extract_media_url(obj):
    """استخراج خودکار لینک دانلود صوتی از ساختارهای رایج JSON."""
    if isinstance(obj, str) and obj.startswith(("http://", "https://")):
        return obj
    if isinstance(obj, dict):
        for k in ("download_url", "audio_url", "mp3_url", "stream_url", "url", "link", "file", "download"):
            val = obj.get(k)
            if isinstance(val, str) and val.startswith(("http://", "https://")):
                return val
        for k in ("data", "result", "track", "audio", "item"):
            val = obj.get(k)
            if isinstance(val, (dict, list)):
                found = _extract_media_url(val)
                if found:
                    return found
    if isinstance(obj, list):
        for item in obj:
            found = _extract_media_url(item)
            if found:
                return found
    return None


GFW_MUSIC_SEARCH_BASE = os.getenv("GFW_MUSIC_SEARCH_BASE", "https://api.gfwdev.ir/music/search").strip().rstrip("/")


def _get_gfw_music_search_key():
    return (
        os.getenv("GFW_MUSIC_SEARCH_API_KEY")
        or os.getenv("GFW_API_KEY")
        or ""
    ).strip()


def search_gfw_music(query, max_results=5):
    """جست‌وجوی آهنگ با وب‌سرویس GFw Music Search API."""
    api_key = _get_gfw_music_search_key()
    if not api_key:
        raise RuntimeError("متغیر محیطی GFW_MUSIC_SEARCH_API_KEY در Render تنظیم نشده است.")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "X-API-Key": api_key,
    }
    q_enc = urllib.parse.quote(query, safe="")
    k_enc = urllib.parse.quote(api_key, safe="")
    endpoints = [
        f"{GFW_MUSIC_SEARCH_BASE}?q={q_enc}&key={k_enc}",
        f"{GFW_MUSIC_SEARCH_BASE}?query={q_enc}&key={k_enc}",
        f"{GFW_MUSIC_SEARCH_BASE}?q={q_enc}&apikey={k_enc}",
        f"{GFW_MUSIC_SEARCH_BASE}?q={q_enc}",
    ]

    last_err = None
    for ep in endpoints:
        try:
            print(f"[GFw Music Search] Trying {ep}...", flush=True)
            data = _
