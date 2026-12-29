from datetime import datetime, timedelta, timezone
import json
import os
import re
import sys
import tempfile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

URL = "https://raw.githubusercontent.com/qwerty180506/json/refs/heads/main/geohoster.m3u"
OUTPUT_FILE = "hot.json"
PREFERRED_GROUPS = {"bblive", "sports"}  # Case-insensitive
HDNTL_RE = re.compile(r"hdntl=[^&\s\"'}\\]+")
GROUP_RE = re.compile(r'group-title="([^"]*)"', re.IGNORECASE)


def extract_hdntl(text: str) -> str:
    match = HDNTL_RE.search(text)
    return match.group(0) if match else ""


def parse_m3u_entries(raw_text: str) -> list[dict]:
    entries: list[dict] = []
    current: dict | None = None

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF:"):
            group_match = GROUP_RE.search(line)
            current = {
                "group": group_match.group(1).strip() if group_match else "",
                "cookie": "",
                "exthttp": "",
                "url": "",
            }
            entries.append(current)
        elif line.startswith("#EXTVLCOPT:http-cookie="):
            if current is not None:
                current["cookie"] = line.split("=", 1)[1].strip()
        elif line.startswith("#EXTHTTP:"):
            if current is not None:
                current["exthttp"] = line.split(":", 1)[1].strip()
        elif not line.startswith("#"):
            if current is None:
                current = {"group": "", "cookie": "", "exthttp": "", "url": line}
                entries.append(current)
            else:
                current["url"] = line
            current = None

    return entries


def get_ist_now() -> str:
    try:
        tz = ZoneInfo("Asia/Kolkata")
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(tz).strftime("%H:%M %d-%m-%Y")


def write_json_atomic(path: str, payload: list[dict]) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(prefix=".hot_", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def main() -> int:
    try:
        response = requests.get(
            URL,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=(5, 15),
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"Failed to fetch M3U: {exc}", file=sys.stderr)
        return 1

    entries = parse_m3u_entries(response.text)
    if not entries:
        print("No M3U entries found.", file=sys.stderr)
        return 1

    # 1. Prefer BBLIVE / Sports groups (case-insensitive)
    candidates = [
        e for e in entries
        if e["group"].lower() in PREFERRED_GROUPS
    ]
    # 2. Fallback to any entry in the playlist if preferred groups aren't present
    if not candidates:
        candidates = entries

    cookie_value = ""
    matched_entry = None
    for entry in candidates:
        for field in ("cookie", "exthttp", "url"):
            token = extract_hdntl(entry[field])
            if token:
                cookie_value = token
                matched_entry = entry
                break
        if cookie_value:
            break

    if not cookie_value:
        print("HDNTL token not found.", file=sys.stderr)
        return 1

    ist_now = get_ist_now()
    payload = [
        {"last_updated": ist_now},
        {"cookie": cookie_value},
    ]

    try:
        write_json_atomic(OUTPUT_FILE, payload)
    except OSError as exc:
        print(f"Failed to write {OUTPUT_FILE}: {exc}", file=sys.stderr)
        return 1

    print("Successfully updated", OUTPUT_FILE)
    print("Matched group:", matched_entry["group"] if matched_entry else "unknown")
    print("Last updated:", ist_now, "IST")
    return 0


if __name__ == "__main__":
    sys.exit(main())
