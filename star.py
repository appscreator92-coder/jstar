
import requests
import json
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==========================================
# CONFIGURATION
# ==========================================

API_URL = "https://stream4liv.netlify.app/api/gio?force=true"

OUTPUT_FILE = "star1.json"

MAX_WORKERS = 20
TIMEOUT = 15

DEFAULT_USER_AGENT = (
    "JioTVPlus/2.8.4_2076/PlugX(PlugX;JioSTB) "
    "JioTvPlus-AndroidTv"
)

# ==========================================
# FETCH CHANNEL DATA
# ==========================================

print("Fetching JioTV API...")

try:
    response = requests.get(
        API_URL,
        headers={"User-Agent": DEFAULT_USER_AGENT},
        timeout=30
    )
    response.raise_for_status()

    api_data = response.json()
    channels = api_data.get("channels", [])

    if not isinstance(channels, list):
        raise ValueError("Invalid channels format in API response")

    print(f"Total channels found: {len(channels)}")

except Exception as e:
    print(f"API Error: {e}")
    raise SystemExit(1)


# ==========================================
# CHECK EACH CHANNEL
# ==========================================

def check_channel(channel):

    channel_id = str(
        channel.get("raw_id")
        or channel.get("id", "")
    )

    channel_name = channel.get("name", "Unknown")
    stream_url = (
        channel.get("stream_url")
        or channel.get("url")
        or ""
    )

    user_agent = channel.get("userAgent") or DEFAULT_USER_AGENT

    result = {
        "channel_id": channel_id,
        "channel_name": channel_name,
        "status": "failed",
        "http_code": 0,
        "final_url": stream_url
    }

    if not stream_url:
        result["error"] = "Stream URL missing"
        return result

    headers = {
        "User-Agent": user_agent,
        "Accept": "*/*",
        "Connection": "keep-alive"
    }

    try:
        # Test the actual stream URL
        r = requests.get(
            stream_url,
            headers=headers,
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        )

        result["http_code"] = r.status_code
        result["final_url"] = r.url

        if 200 <= r.status_code < 300:
            result["status"] = "success"
        else:
            result["error"] = r.reason

        r.close()

    except requests.exceptions.Timeout:
        result["error"] = "Timeout"

    except requests.exceptions.ConnectionError:
        result["error"] = "Connection Error"

    except Exception as e:
        result["error"] = str(e)

    return result


# ==========================================
# MULTITHREADED TESTING
# ==========================================

successful_results = []
failed_results = []

completed = 0
total = len(channels)

print("\nChecking channel streams...\n")

with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

    futures = {
        executor.submit(check_channel, channel): channel
        for channel in channels
    }

    for future in as_completed(futures):

        result = future.result()
        completed += 1

        if result["status"] == "success":
            successful_results.append(result)
            status = "OK"
        else:
            failed_results.append(result)
            status = "FAILED"

        print(
            f"[{completed}/{total}] "
            f"{status} - {result['channel_name']} "
            f"({result['http_code']})"
        )


# ==========================================
# GENERATE JSON REPORT
# ==========================================

# Preserve original API channel order
order = {
    str(c.get("raw_id") or c.get("id", "")): i
    for i, c in enumerate(channels)
}

successful_results.sort(
    key=lambda x: order.get(x["channel_id"], 999999)
)

failed_results.sort(
    key=lambda x: order.get(x["channel_id"], 999999)
)

report = {
    "source_url": API_URL,
    "total_channels": total,
    "successful_channels": len(successful_results),
    "failed_channels": len(failed_results),
    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "successful_results": successful_results,
    "failed_results": failed_results
}

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    json.dump(
        report,
        f,
        indent=4,
        ensure_ascii=False
    )


# ==========================================
# SUMMARY
# ==========================================

print("\n================================")
print("         FINAL REPORT")
print("================================")

print(f"Total Channels     : {total}")
print(f"Successful         : {len(successful_results)}")
print(f"Failed             : {len(failed_results)}")

print(f"\nJSON saved as: {OUTPUT_FILE}")

print("================================")
