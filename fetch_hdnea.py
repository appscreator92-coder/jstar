
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

# ---------------- CONFIGURATION ----------------

SOURCE_URL = os.getenv(
    "SOURCE_URL",
    "https://raw.githubusercontent.com/appscreator92-coder/index/refs/heads/main/jnew7.json"
)

OUTPUT_FILE = os.getenv("OUTPUT_FILE", "hdnea_tokens.json")

MAX_WORKERS = int(os.getenv("MAX_WORKERS", "5"))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "30"))
RETRY_COUNT = int(os.getenv("RETRY_COUNT", "2"))

IST_TZ = ZoneInfo("Asia/Kolkata")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/json,*/*",
    "Referer": "https://b4uplay.com/",
}

_thread_local = threading.local()


# ---------------- SESSION ----------------

def get_session():
    if not hasattr(_thread_local, "session"):
        session = requests.Session()
        session.headers.update(HEADERS)
        _thread_local.session = session

    return _thread_local.session


def get_ist_timestamp():
    return datetime.now(IST_TZ).strftime("%Y-%m-%d %H:%M:%S IST")


# ---------------- SOURCE CHANNELS ----------------

def get_source_channels():

    response = requests.get(
        SOURCE_URL,
        headers=HEADERS,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    if not isinstance(data, list):
        raise ValueError("Source JSON must contain a list of channels.")

    channels = []

    for item in data:

        if not isinstance(item, dict):
            continue

        channel_id = str(item.get("id", "")).strip()
        channel_name = str(item.get("name", channel_id)).strip()

        if channel_id:
            channels.append({
                "id": channel_id,
                "name": channel_name
            })

    return channels


# ---------------- EXTRACT DATA ----------------

def extract_variable(content, variable):

    patterns = [
        rf'\b{re.escape(variable)}\s*=\s*"([^"\\]*(?:\\.[^"\\]*)*)"',
        rf"\b{re.escape(variable)}\s*=\s*'([^'\\]*(?:\\.[^'\\]*)*)'",
        rf'\b{re.escape(variable)}\s*:\s*"([^"\\]*(?:\\.[^"\\]*)*)"',
        rf"\b{re.escape(variable)}\s*:\s*'([^'\\]*(?:\\.[^'\\]*)*)'",
    ]

    for pattern in patterns:

        match = re.search(pattern, content)

        if match:
            return match.group(1).strip()

    return ""


def extract_boolean(content, variable):

    match = re.search(
        rf"\b{re.escape(variable)}\s*[:=]\s*(true|false)\b",
        content,
        re.IGNORECASE
    )

    if match:
        return match.group(1).lower() == "true"

    return None


# ---------------- DIRECT REQUEST ----------------

def request_direct(target_url):

    session = get_session()

    # No proxy, no worker, no fallback.
    return session.get(
        target_url,
        timeout=REQUEST_TIMEOUT,
        allow_redirects=True
    )


# ---------------- RESPONSE PROCESSING ----------------

def evaluate_response(channel, response):

    channel_id = channel["id"]
    channel_name = channel["name"]

    body = response.text

    geo_blocked = extract_boolean(body, "IS_GEO_BLOCKED")
    stream_url = extract_variable(body, "STREAM_URL")
    fetch_error = extract_variable(body, "fetchError")

    if geo_blocked is True:

        return {
            "channel_id": channel_id,
            "channel_name": channel_name,
            "status": "geo_blocked",
            "http_code": response.status_code,
            "error": fetch_error or "Geo restricted"
        }

    if not stream_url:

        return {
            "channel_id": channel_id,
            "channel_name": channel_name,
            "status": "failed",
            "http_code": response.status_code,
            "error": fetch_error or "Stream URL not found"
        }

    if not stream_url.startswith(("http://", "https://")):

        return {
            "channel_id": channel_id,
            "channel_name": channel_name,
            "status": "failed",
            "http_code": response.status_code,
            "error": "Invalid stream URL"
        }

    return {
        "channel_id": channel_id,
        "channel_name": channel_name,
        "status": "success",
        "http_code": response.status_code,
        "final_url": stream_url
    }


# ---------------- RETRIES ----------------

def fetch_with_retries(channel, target_url):

    for attempt in range(RETRY_COUNT + 1):

        try:

            response = request_direct(target_url)
            response.raise_for_status()

            return evaluate_response(channel, response)

        except requests.RequestException as error:

            if attempt < RETRY_COUNT:
                time.sleep(2 ** attempt)
                continue

            return {
                "channel_id": channel["id"],
                "channel_name": channel["name"],
                "status": "failed",
                "http_code": getattr(
                    getattr(error, "response", None),
                    "status_code",
                    0
                ),
                "error": str(error)
            }

        except Exception as error:

            return {
                "channel_id": channel["id"],
                "channel_name": channel["name"],
                "status": "failed",
                "http_code": 0,
                "error": str(error)
            }


# ---------------- CHANNEL FETCH ----------------

def fetch_channel(channel):

    target_url = (
        f"https://b4uplay.com/api/vizha/play.php?id={channel['id']}"
    )

    return fetch_with_retries(channel, target_url)


# ---------------- MAIN ----------------

def main():

    print("Fetching channel list...")

    channels = get_source_channels()

    total = len(channels)

    print(f"Total channels: {total}")
    print("Connection mode: DIRECT")
    print("Proxy: DISABLED")
    print("Indian proxy fallback: DISABLED")
    print("------------------------------------------")

    successful_results = []
    geo_blocked_results = []
    failed_results = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

        futures = {
            executor.submit(fetch_channel, channel): channel
            for channel in channels
        }

        completed = 0

        for future in as_completed(futures):

            result = future.result()

            completed += 1

            status = result["status"]

            if status == "success":

                successful_results.append(result)

                print(
                    f"[{completed}/{total}] SUCCESS: "
                    f"{result['channel_name']}"
                )

            elif status == "geo_blocked":

                geo_blocked_results.append(result)

                print(
                    f"[{completed}/{total}] GEO_BLOCKED: "
                    f"{result['channel_name']}"
                )

            else:

                failed_results.append(result)

                print(
                    f"[{completed}/{total}] FAILED: "
                    f"{result['channel_name']} - "
                    f"{result.get('error', 'Unknown error')}"
                )

    # Preserve original channel order.

    source_order = {
        channel["id"]: index
        for index, channel in enumerate(channels)
    }

    successful_results.sort(
        key=lambda x: source_order.get(x["channel_id"], 999999)
    )

    geo_blocked_results.sort(
        key=lambda x: source_order.get(x["channel_id"], 999999)
    )

    failed_results.sort(
        key=lambda x: source_order.get(x["channel_id"], 999999)
    )

    ist_now = get_ist_timestamp()

    output = {
        "source_url": SOURCE_URL,
        "total_channels": total,
        "successful_channels": len(successful_results),
        "geo_blocked_channels": len(geo_blocked_results),
        "failed_channels": len(failed_results),
        "timestamp": ist_now,
        "successful_results": successful_results,
        "geo_blocked_results": geo_blocked_results,
        "failed_results": failed_results
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:

        json.dump(
            output,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\n---------------- SUMMARY ----------------")

    print(f"Timestamp:   {ist_now}")
    print(f"Total:       {total}")
    print(f"Successful:  {len(successful_results)}")
    print(f"Geo Blocked: {len(geo_blocked_results)}")
    print(f"Failed:      {len(failed_results)}")
    print(f"Output:      {OUTPUT_FILE}")

    print("------------------------------------------")


if __name__ == "__main__":
    main()
