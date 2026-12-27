
import sys
import json
import re
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==========================================
# CONFIGURATION
# ==========================================

API_URL = "https://raw.githubusercontent.com/qwerty180506/json/refs/heads/main/geostb.m3u"

MAX_WORKERS = 20
TIMEOUT = 20

DEFAULT_USER_AGENT = (
    "JioTVPlus/2.8.4_2076/PlugX(PlugX;JioSTB) "
    "JioTvPlus-AndroidTv"
)

# ==========================================
# LOGGING
# ==========================================

def log(message):
    print(message, file=sys.stderr, flush=True)


# ==========================================
# PARSE EXTINF ATTRIBUTES
# ==========================================

def parse_attributes(line):

    attributes = {}

    pattern = r'([\w-]+)="([^"]*)"'

    for match in re.finditer(pattern, line):
        attributes[match.group(1)] = match.group(2)

    return attributes


# ==========================================
# PARSE M3U PLAYLIST
# ==========================================

def parse_m3u(content):

    channels = []
    current = None

    for raw_line in content.splitlines():

        line = raw_line.strip()

        if not line:
            continue

        # New channel
        if line.startswith("#EXTINF:"):

            if current and current.get("url"):
                channels.append(current)

            attributes = parse_attributes(line)

            current = {
                "channel_id": attributes.get("tvg-id", ""),
                "channel_name": (
                    attributes.get("tvg-name")
                    or line.split(",", 1)[-1].strip()
                ),
                "logo": attributes.get("tvg-logo", ""),
                "group": attributes.get("group-title", ""),
                "url": "",
                "manifest_type": "",
                "license_type": "",
                "license_keys": [],
                "user_agent": DEFAULT_USER_AGENT,
                "cookie": ""
            }

            continue

        if current is None:
            continue

        # ======================================
        # KODIPROP
        # ======================================

        if line.startswith("#KODIPROP:"):

            prop = line[len("#KODIPROP:"):]

            if "=" not in prop:
                continue

            key, value = prop.split("=", 1)

            key = key.strip()
            value = value.strip()

            if key.endswith("manifest_type"):
                current["manifest_type"] = value

            elif key.endswith("license_type"):
                current["license_type"] = value

            elif key.endswith("license_key"):

                # Multiple ClearKey pairs
                for pair in value.split(","):

                    if ":" not in pair:
                        continue

                    key_id, key_value = pair.split(":", 1)

                    current["license_keys"].append({
                        "key_id": key_id.strip(),
                        "key": key_value.strip()
                    })

            elif key.endswith("stream_headers"):

                for header in value.split("&"):

                    if "=" not in header:
                        continue

                    header_name, header_value = header.split("=", 1)

                    header_name = header_name.strip().lower()

                    if header_name == "user-agent":
                        current["user_agent"] = header_value.strip()

                    elif header_name == "cookie":
                        current["cookie"] = header_value.strip()

            continue

        # ======================================
        # VLC OPTIONS
        # ======================================

        if line.startswith("#EXTVLCOPT:"):

            option = line[len("#EXTVLCOPT:"):]

            if "=" in option:

                key, value = option.split("=", 1)

                if key.strip() == "http-user-agent":
                    current["user_agent"] = value.strip()

                elif key.strip() == "http-cookie":
                    current["cookie"] = value.strip()

            continue

        # ======================================
        # EXTHTTP COOKIE
        # ======================================

        if line.startswith("#EXTHTTP:"):

            try:
                data = json.loads(line[len("#EXTHTTP:"):])

                if data.get("cookie"):
                    current["cookie"] = data["cookie"]

            except (json.JSONDecodeError, AttributeError):
                pass

            continue

        # Ignore other M3U directives
        if line.startswith("#"):
            continue

        # Stream URL
        if line.startswith(("http://", "https://")):
            current["url"] = line

    # Append final channel
    if current and current.get("url"):
        channels.append(current)

    return channels


# ==========================================
# FETCH M3U
# ==========================================

def fetch_channels():

    log("Fetching Geo STB M3U playlist...")

    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "*/*"
    }

    response = requests.get(
        API_URL,
        headers=headers,
        timeout=40
    )

    response.raise_for_status()

    channels = parse_m3u(response.text)

    log(f"Total channels found: {len(channels)}")

    return channels


# ==========================================
# CHECK INDIVIDUAL CHANNEL
# ==========================================

def check_channel(channel):

    channel_id = channel["channel_id"]
    channel_name = channel["channel_name"]
    stream_url = channel["url"]

    user_agent = (
        channel.get("user_agent")
        or DEFAULT_USER_AGENT
    )

    result = {
        "channel_id": channel_id,
        "channel_name": channel_name,
        "group": channel.get("group", ""),
        "logo": channel.get("logo", ""),
        "manifest_type": channel.get("manifest_type", ""),
        "license_type": channel.get("license_type", ""),
        "license_keys": channel.get("license_keys", []),
        "user_agent": user_agent,
        "cookie": channel.get("cookie", ""),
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

    if channel.get("cookie"):
        headers["Cookie"] = channel["cookie"]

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

    log("Starting Geo STB channel verification...")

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

                result = {
                    "channel_id": channel.get("channel_id", ""),
                    "channel_name": channel.get("channel_name", ""),
                    "status": "failed",
                    "http_code": 0,
                    "final_url": channel.get("url", ""),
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

        "successful_channels": len(successful_results),

        "failed_channels": len(failed_results),

        "timestamp": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        ),

        "successful_results": successful_results,

        "failed_results": failed_results
    }

    # JSON only to stdout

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
    log("Geo STB JSON report generated successfully.")


# ==========================================
# ENTRY POINT
# ==========================================

if __name__ == "__main__":

    try:
        main()

    except Exception as e:

        log(f"FATAL ERROR: {e}")
        sys.exit(1)
