
import sys
import json
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==========================================
# CONFIGURATION
# ==========================================

API_URL = "https://stream4liv.netlify.app/api/channels"

MAX_WORKERS = 20
TIMEOUT = 20

DEFAULT_USER_AGENT = (
    "JioTVPlus/2.8.4_2076/PlugX(PlugX;JioSTB) "
    "JioTvPlus-AndroidTv"
)

# ==========================================
# LOGGING
# Progress goes to stderr.
# stdout contains JSON only.
# ==========================================

def log(message):
    print(message, file=sys.stderr, flush=True)


# ==========================================
# FETCH API
# ==========================================

def fetch_channels():

    log("Fetching JioTV API...")

    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "application/json"
    }

    response = requests.get(
        API_URL,
        headers=headers,
        timeout=40
    )

    response.raise_for_status()

    data = response.json()

    # Direct JSON array
    if isinstance(data, list):
        channels = data

    # Support object format too
    elif isinstance(data, dict):
        channels = data.get("channels", [])

    else:
        raise ValueError("Invalid API response format")

    if not isinstance(channels, list):
        raise ValueError("Invalid API channels format")

    # Only process Jio channels
    channels = [
        channel for channel in channels
        if isinstance(channel, dict)
        and str(channel.get("source", "")).lower() == "jio"
    ]

    log(f"Jio channels found: {len(channels)}")

    return channels


# ==========================================
# CHECK INDIVIDUAL CHANNEL
# ==========================================

def check_channel(channel):

    channel_id = str(
        channel.get("raw_id")
        or channel.get("id")
        or ""
    )

    # Remove jio- prefix if raw_id is unavailable
    if channel_id.startswith("jio-"):
        channel_id = channel_id[4:]

    channel_name = channel.get("name", "Unknown")

    stream_url = (
        channel.get("stream_url")
        or channel.get("url")
        or ""
    )

    user_agent = (
        channel.get("userAgent")
        or DEFAULT_USER_AGENT
    )

    result = {
        "channel_id": channel_id,
        "channel_name": channel_name,
        "status": "failed",
        "http_code": 0,
        "final_url": stream_url
    }

    if not stream_url:
        result["error"] = "Missing stream URL"
        return result

    headers = {
        "User-Agent": user_agent,
        "Accept": "*/*",
        "Connection": "keep-alive",
        "Range": "bytes=0-0"
    }

    try:

        response = requests.get(
            stream_url,
            headers=headers,
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        )

        result["http_code"] = response.status_code
        result["final_url"] = response.url

        if 200 <= response.status_code < 300:

            result["status"] = "success"

        else:

            result["error"] = (
                response.reason or "HTTP Error"
            )

        response.close()

    except requests.exceptions.Timeout:

        result["error"] = "Request Timeout"

    except requests.exceptions.ConnectionError:

        result["error"] = "Connection Error"

    except requests.exceptions.RequestException as e:

        result["error"] = str(e)

    except Exception as e:

        result["error"] = str(e)

    return result


# ==========================================
# MAIN PROCESS
# ==========================================

def main():

    channels = fetch_channels()

    total = len(channels)

    successful_results = []
    failed_results = []

    log("Starting Jio channel verification...")

    # Preserve original channel ordering
    results = [None] * total

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(check_channel, channel): index
            for index, channel in enumerate(channels)
        }

        completed = 0

        for future in as_completed(futures):

            index = futures[future]

            try:

                result = future.result()

            except Exception as e:

                channel = channels[index]

                channel_id = str(
                    channel.get("raw_id")
                    or channel.get("id")
                    or ""
                )

                if channel_id.startswith("jio-"):
                    channel_id = channel_id[4:]

                result = {
                    "channel_id": channel_id,
                    "channel_name": channel.get(
                        "name", "Unknown"
                    ),
                    "status": "failed",
                    "http_code": 0,
                    "final_url": (
                        channel.get("stream_url")
                        or channel.get("url")
                        or ""
                    ),
                    "error": str(e)
                }

            results[index] = result

            completed += 1

            log(
                f"[{completed}/{total}] "
                f"{result['status'].upper()} - "
                f"{result['channel_name']} "
                f"({result['http_code']})"
            )

    # ======================================
    # SEPARATE SUCCESS AND FAILED RESULTS
    # ======================================

    for result in results:

        if result["status"] == "success":

            successful_results.append(result)

        else:

            failed_results.append(result)

    # ======================================
    # GENERATE REPORT
    # ======================================

    report = {

        "source_url": API_URL,

        "total_channels": total,

        "successful_channels": len(
            successful_results
        ),

        "failed_channels": len(
            failed_results
        ),

        "timestamp": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        ),

        "successful_results": successful_results,

        "failed_results": failed_results
    }

    # Print pure JSON to stdout
    json.dump(
        report,
        sys.stdout,
        indent=4,
        ensure_ascii=False
    )

    sys.stdout.write("\n")
    sys.stdout.flush()

    log("----------------------------------")
    log(f"Total: {total}")
    log(f"Successful: {len(successful_results)}")
    log(f"Failed: {len(failed_results)}")
    log("Jio JSON report generated successfully.")


# ==========================================
# ENTRY POINT
# ==========================================

if __name__ == "__main__":

    try:

        main()

    except Exception as e:

        log(f"FATAL ERROR: {e}")
        sys.exit(1)
