
from datetime import datetime
import json
import re
import sys
from zoneinfo import ZoneInfo

import requests

URL = "https://raw.githubusercontent.com/qwerty180506/json/refs/heads/main/geohoster.m3u"
OUTPUT_FILE = "hot.json"


def extract_hdntl(channel):
    # Check cookie first, then stream URLs
    sources = [
        channel.get("cookie", ""),
        channel.get("stream_url", ""),
        channel.get("url", "")
    ]

    for source in sources:
        if not isinstance(source, str):
            continue

        match = re.search(r'hdntl=[^;\s,"&]+', source)

        if match:
            return match.group(0)

    return ""


def main() -> int:
    try:
        response = requests.get(
            URL,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=(5, 15)
        )
        response.raise_for_status()
        data = response.json()

    except (requests.RequestException, ValueError) as exc:
        print(f"Failed to fetch API: {exc}", file=sys.stderr)
        return 1

    if not isinstance(data, list):
        print("Invalid API response.", file=sys.stderr)
        return 1

    # Find Hotstar channels
    hotstar_channels = [
        channel for channel in data
        if isinstance(channel, dict)
        and str(channel.get("group", "")).strip().lower() == "BBLIVE"
    ]

    if not hotstar_channels:
        print("No Hotstar group found.", file=sys.stderr)
        return 1

    # Extract first available HDNTL token
    cookie_value = ""

    for channel in hotstar_channels:
        cookie_value = extract_hdntl(channel)

        if cookie_value:
            break

    if not cookie_value:
        print("Hotstar HDNTL token not found.", file=sys.stderr)
        return 1

    ist_now = datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%H:%M %d-%m-%Y")

    payload = [
        {"last_updated": ist_now},
        {"cookie": cookie_value}
    ]

    try:
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    except OSError as exc:
        print(f"Failed to write {OUTPUT_FILE}: {exc}", file=sys.stderr)
        return 1

    print("Successfully updated", OUTPUT_FILE)
    print("Hotstar channels found:", len(hotstar_channels))
    print("Last updated:", ist_now, "IST")

    return 0


if __name__ == "__main__":
    sys.exit(main())
