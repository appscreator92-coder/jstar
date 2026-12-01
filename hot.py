from datetime import datetime
import json
import re
import sys
from zoneinfo import ZoneInfo
import requests

URL = "https://raw.githubusercontent.com/maybetv/jojo/refs/heads/main/bm.m3u"
OUTPUT_FILE = "hot.json"
EXTHTTP_PATTERN = re.compile(r"^#EXTHTTP:(\{.*\})$", re.MULTILINE)
FALLBACK_COOKIE_PATTERN = re.compile(
    r"(?:http-cookie=|(?<![?&])cookie=)([^\s&\r\n\"']+)"
)


def extract_cookie(content: str) -> str | None:
  for match in EXTHTTP_PATTERN.finditer(content):
    try:
      ext_http = json.loads(match.group(1))
    except json.JSONDecodeError:
      continue

    if isinstance(ext_http, dict):
      cookie = ext_http.get("Cookie") or ext_http.get("cookie")
      if isinstance(cookie, str) and cookie.strip():
        return cookie.strip()

  fallback = FALLBACK_COOKIE_PATTERN.search(content)
  if fallback:
    return fallback.group(1).strip()

  return None


def build_payload(cookie_value: str, timestamp: str | None = None) -> list[dict[str, str]]:
  ist_now = timestamp or datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%H:%M %d-%m-%Y")
  payload = [
      {"last_updated": ist_now},
      {"cookie": cookie_value},
  ]
  if not (
      isinstance(payload, list)
      and len(payload) == 2
      and set(payload[0].keys()) == {"last_updated"}
      and set(payload[1].keys()) == {"cookie"}
  ):
    raise ValueError("Payload does not match required schema")
  return payload


def main() -> int:
  try:
    response = requests.get(
        URL,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=(5, 15),
    )
    response.raise_for_status()
  except requests.RequestException as exc:
    print(f"Failed to fetch playlist: {exc}", file=sys.stderr)
    return 1

  cookie_value = extract_cookie(response.text)
  if not cookie_value:
    print("Cookie could not be found in the playlist.", file=sys.stderr)
    return 1

  payload = build_payload(cookie_value)

  try:
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
      json.dump(payload, f, indent=2)
  except OSError as exc:
    print(f"Failed to write {OUTPUT_FILE}: {exc}", file=sys.stderr)
    return 1

  print(f"Successfully updated {OUTPUT_FILE} at {payload[0]['last_updated']} IST")
  return 0


if __name__ == "__main__":
  sys.exit(main())
