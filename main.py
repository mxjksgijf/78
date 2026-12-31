import os
import time
import random
import re
import logging
from pathlib import Path
from database import Database
from audio_engine import (
    google_search_music,
    search_deezer_music,
    search_itunes_music,
    search_musicbrainz_music,
    download_audio,
    download_via_gfw_spotify,
    apply_audio_effects,
)

try:
    from audio_engine import search_youtube_music
except ImportError:
    def search_youtube_music(query, limit=5):
        return google_search_music(query, limit)

try:
    from audio_engine import search_gfw_music
except ImportError:
    def search_gfw_music(query, limit=5):
        import json, urllib.request, urllib.parse
        api_key = os.getenv("GFW_MUSIC_SEARCH_API_KEY", "").strip()
        if not api_key:
            return []
        url = "https://api.gfwdev.ir/music/search?" + urllib.parse.urlencode({
            "q": query,
            "limit": limit,
            "key": api_key,
        })
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Authorization": f"Bearer {api_key}",
            "x-api-key": api_key,
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="ignore"))
        items = raw if isinstance(raw, list) else (
            raw.get("results") or raw.get("data") or raw.get("items") or raw.get("songs") or []
        )
        results = []
        for idx, item in enumerate(items[:limit], start=1):
            if not isinstance(item, dict):
                continue
            title = item.get("title") or item.get("name") or query
            artist = item.get("artist") or item.get("singer") or ""
            full_title = f"{artist} - {title}".strip(" -") if artist else title
            dl_url = item.get("download_url") or item.get("url") or item.get("link") or ""
            results.append({
                "id": idx,
                "title": full_title,
                "url": dl_url,
                "source": "GFw Music Search",
            })
        return results

logging.basicConfig(level=logging.INFO)

db = Database()
def is_creator(user_guid):
    try:
        return db.is_creator(user_guid)
    except Exception:
        return False

def is_owner(user_guid):
    try:
        return db.is_owner(user_guid)
    except Exception:
        return False

async def get_replied_user_guid(client, chat_guid, replied_msg):
    """استخراج GUID کاربر پیام ریپلای‌شده"""
    if not replied_msg:
        return None
    rmsg = await fetch_replied_message(client, chat_guid, replied_msg)
    if not rmsg:
        return None
    return rmsg.get("author_object_guid") or rmsg.get("author_guid")

class PlayerState:
    def __init__(self):
        self.queue = []
        self.history = []
        self.current = None
        self.paused = False
        self.repeat = "off"  # off | track | list
        self.shuffle = False
        self.volume = 100
        self.speed = 1.0
        self.bass = 0
        self.treble = 0
        self.quality = 192
        self.position = 0
        self.voice_chat_id = None
        self.vc_conn = None
        self.last_search = {}  # {user_guid: [results]}
        self.game = {"active": False, "rounds": 0, "answer": None, "hint": None}

player = PlayerState()

import asyncio

# ذخیره وضعیت ارسال فایل آهنگ برای هر گروه (پیش‌فرض: روشن)
SEND_AUDIO_FILE = {}  # {chat_guid: True/False}
# ذخیره تسک‌های فعال برای هر گروه (پلیر + نوار پیشرفت آنلاین)
ACTIVE_TASKS = {}  # {chat_guid: {"player": ..., "progress_task": ..., "msg_id": ...}}

# قفل برای جلوگیری از اجرای همزمان چند افکت صوتی
FX_LOCK = asyncio.Lock()

def format_time(seconds):
    seconds = max(0, int(seconds or 0))
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"

def _make_bar(value, max_val=100, length=10, fill_char="■", empty_char="□"):
    pct = max(0, min(100, int((value / max_val) * 100))) if max_val > 0 else 0
    filled = max(0, min(length, int((pct / 100) * length)))
    return fill_char * filled + empty_char * (length - filled), pct

def build_progress_text(title, source, elapsed, duration, status="در حال پخش", requester="کاربر"):
    if duration and duration > 0:
        pct = min(100, int((elapsed / duration) * 100))
        filled = min(16, int((elapsed / duration) * 16))
    else:
        pct = 0
        filled = 0
    prog_bar = "█" * filled + "░" * (16 - filled)

    vol_val = int(getattr(player, "volume", 100))
    vol_bar, _ = _make_bar(min(vol_val, 100), max_val=100, length=10)
    vol_pct = vol_val
    bass_bar, bass_pct = _make_bar(getattr(player, "bass", 0), max_val=100, length=10)
    treble_bar, treble_pct = _make_bar(getattr(player, "treble", 0), max_val=100, length=10)

    repeat_map = {"off": "خاموش", "track": "آهنگ", "list": "لیست"}
    repeat_fa = repeat_map.get(getattr(player, "repeat", "off"), "خاموش")
    queue_len = len(getattr(player, "queue", []))
    speed = getattr(player, "speed", 1.0)
    channel = os.getenv("CHANNEL_ID", "").strip()
    channel_line = f"\n• کانال رسمی : {channel}" if channel else ""

    now_str = time.strftime("%Y/%m/%d - %H:%M:%S")
    return (
        f"╭───── ⸝ Now ♪ Playing ⸝ ─────╮\n"
        f"🎼 عنوان : 『 {title} 』\n\n"
        f"📊 اطلاعات پخش\n"
        f"• وضعیت : {status}\n"
        f"• درخواست : {requester}\n"
        f"• پخش در : گروه\n"
        f"• دیتا : منبع : {source}\n"
        f"• صف انتظار : {queue_len} موزیک \\ تکرار : {repeat_fa}\n"
        f"• تایم : {now_str}\n\n"
        f"🎚 اکولایزر و خروجی\n"
        f"• قدرت صدا : [{vol_bar}] {vol_pct}%\n"
        f"• کوبش (بیس) : [{bass_bar}] {bass_pct}%\n"
        f"• شفافیت (تریبل) : [{treble_bar}] {treble_pct}%\n"
        f"• کیفیت : {getattr(player, 'quality', 192)}kbps HQ • {speed}x\n\n"
        f"{format_time(elapsed)} {prog_bar}\n"
        f"{format_time(duration)} ({pct}%)\n"
        f"       ⇄   ◃◃   ||   ▹▹   ↻"
        f"{channel_line}\n"
        f"╰─────────────────────────╯"
    )

async def live_progress_updater(client, chat_guid, message_id, title, source, duration):
    start_time = time.time()
    try:
        while True:
            elapsed = time.time() - start_time
            if duration and elapsed >= duration:
                final_text = build_progress_text(
                    title, source, duration, duration, status="پایان پخش ✅"
                )
                try:
                    await client.edit_message(chat_guid, message_id, final_text)
                except Exception:
                    pass
                break

            text = build_progress_text(
                title, source, elapsed, duration, status="در حال پخش ▶️"
            )
            try:
                await client.edit_message(chat_guid, message_id, text)
            except Exception:
                pass
            await asyncio.sleep(5)
    except asyncio.CancelledError:
        elapsed = time.time() - start_time
        stopped_text = build_progress_text(
            title, source, elapsed, duration, status="متوقف شد ⏹"
        )
        try:
            await client.edit_message(chat_guid, message_id, stopped_text)
        except Exception:
            pass
        raise

async def stop_playback(chat_guid):
    state = ACTIVE_TASKS.pop(chat_guid, None)
    if not state:
        # حتی اگر تسک فعال نبود، اتصال قدیمی vc_conn روی player بسته شود
        vc_conn = getattr(player, "vc_conn", None)
        if vc_conn:
            for method_name in ("close", "disconnect", "leave", "stop"):
                method = getattr(vc_conn, method_name, None)
                if callable(method):
                    try:
                        res = method()
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception:
                        pass
            player.vc_conn = None
        player.current = None
        player.paused = False
        return False

    progress_task = state.get("progress_task")
    if progress_task and not progress_task.done():
        progress_task.cancel()
        try:
            await progress_task
        except asyncio.CancelledError:
            pass

    vc_conn = state.get("player") or getattr(player, "vc_conn", None)
    if vc_conn:
        for method_name in ("stop", "leave", "close", "disconnect"):
            method = getattr(vc_conn, method_name, None)
            if callable(method):
                try:
                    res = method()
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    pass

    player.vc_conn = None
    player.current = None
    player.paused = False
    return True

async def restart_with_effects(client, chat_guid, reply):
    """اعمال واقعی ولوم، سرعت، بیس و تریبل روی آهنگ در حال پخش"""
    if not player.current or not player.current.get("file"):
        return False

    orig_file = player.current["file"]
    if not os.path.exists(orig_file) or not client or not chat_guid:
        return False

    async with FX_LOCK:
        state = ACTIVE_TASKS.get(chat_guid, {})
        start_time = state.get("start_time")
        base_pos = player.position or 0
        elapsed = (time.time() - start_time) if start_time else 0
        seek_sec = max(0, int(base_pos + elapsed))

        fx_file = os.path.join("downloads", "fx_current.mp3")
        await asyncio.to_thread(
            apply_audio_effects,
            orig_file,
            fx_file,
            volume=player.volume,
            speed=player.speed,
            bass=player.bass,
            treble=player.treble,
            seek_sec=seek_sec,
            bitrate=f"{getattr(player, 'quality', 192)}k",
        )

        if not os.path.exists(fx_file):
            await reply("❌ خطا در اعمال افکت روی فایل صوتی.")
            return False

        old_task = state.get("progress_task")
        if old_task and not old_task.done():
            old_task.cancel()
            try:
                await old_task
            except asyncio.CancelledError:
                pass

        vc_conn = state.get("player") or getattr(player, "vc_conn", None)
        if vc_conn:
            for method_name in ("stop", "leave", "close", "disconnect"):
                method = getattr(vc_conn, method_name, None)
                if callable(method):
                    try:
                        res = method()
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception:
                        pass

        player.position = seek_sec
        player.vc_conn = await client.voice_chat_player(chat_guid, Path(fx_file))

        title = player.current.get("title") or "نامشخص"
        duration = player.current.get("duration") or 0
        source = "YouTube" if "youtube" in (player.current.get("url") or "") else "SoundCloud"
        msg_id = state.get("msg_id")

        new_progress_task = None
        if msg_id:
            new_progress_task = asyncio.create_task(
                live_progress_updater(client, chat_guid, msg_id, title, source, duration)
            )

        ACTIVE_TASKS[chat_guid] = {
            "player": player.vc_conn,
            "progress_task": new_progress_task,
            "msg_id": msg_id,
            "start_time": time.time(),
        }
        return True
