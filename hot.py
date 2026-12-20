
from datetime import datetime
import json
import sys
from zoneinfo import ZoneInfo
import requests

URL = "https://stream4liv.netlify.app/api/hotstar"
OUTPUT_FILE = "hot.json"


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

    channels = data.get("channels", [])

    if not channels:
        print("No channels found in API response.", file=sys.stderr)
        return 1

    cookie_value = channels[0].get("cookie", "").strip()

    if not cookie_value:
        print("Cookie not found in first channel.", file=sys.stderr)
        return 1

    ist_now = datetime.now(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%H:%M %d-%m-%Y")

    payload = [
        {
            "last_updated": ist_now
        },
        {
            "cookie": cookie_value
        }
    ]

    try:
        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    except OSError as exc:
        print(f"Failed to write {OUTPUT_FILE}: {exc}", file=sys.stderr)
        return 1

    print(f"Successfully updated {OUTPUT_FILE}")
    print(f"Last updated: {ist_now} IST")

    return 0


if __name__ == "__main__":
    sys.exit(main())
