
import requests
import re
import json
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed

# ================= CONFIGURATION =================

SOURCE_URL = "https://raw.githubusercontent.com/qwerty180506/json/refs/heads/main/geostb.m3u"

MAX_WORKERS = 20
TIMEOUT = 30
MAX_RETRIES = 6

IST = ZoneInfo("Asia/Kolkata")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/plain,*/*",
    "Connection": "keep-alive"
}

RETRY_DELAYS = [5, 10, 20, 30, 45, 60]

# =================================================


def log(message):
    print(message, file=sys.stderr)


def timestamp():
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


def empty_output(error):
    return {
        "source_url": SOURCE_URL,
        "total_channels": 0,
        "successful_channels": 0,
        "failed_channels": 0,
        "timestamp": timestamp(),
        "successful_results": [],
        "failed_results": [],
        "error": error
    }


# ================= DOWNLOAD M3U =================

def download_m3u():

    session = requests.Session()

    for attempt in range(MAX_RETRIES):

        try:
            log(
                f"Downloading playlist "
                f"(attempt {attempt + 1}/{MAX_RETRIES})..."
            )

            response = session.get(
                SOURCE_URL,
                headers=HEADERS,
                timeout=(15, TIMEOUT)
            )

            response.raise_for_status()

            content = response.text.lstrip("\ufeff").strip()

            if not content.startswith("#EXTM3U"):
                raise ValueError(
                    "Downloaded content is not a valid M3U playlist"
                )

            log("Playlist downloaded successfully.")

            return content

        except (
            requests.exceptions.RequestException,
            ValueError
        ) as error:

            log(f"Download failed: {error}")

            if attempt < MAX_RETRIES - 1:

                delay = RETRY_DELAYS[attempt]

                log(f"Retrying in {delay} seconds...")
                time.sleep(delay)

            else:
                log("All playlist download attempts failed.")

    session.close()
    return None


# ================= M3U PARSER =================

def parse_attributes(line):

    return dict(
        re.findall(r'([\w-]+)="([^"]*)"', line)
    )


def extract_hdnea(cookie):

    if not cookie:
        return ""

    match = re.search(
        r'__hdnea__=[^;\s"\']+',
        cookie
    )

    if match:
        return match.group(0)

    return ""


def build_final_url(stream_url, cookie):

    if not stream_url:
        return ""

    if "__hdnea__=" in stream_url:
        return stream_url

    token = extract_hdnea(cookie)

    if not token:
        return stream_url

    separator = "&" if "?" in stream_url else "?"

    return stream_url + separator + token


def parse_m3u(content):

    channels = []
    current = None

    for raw_line in content.splitlines():

        line = raw_line.strip()

        if not line:
            continue

        if line.startswith("#EXTINF:"):

            if current and current.get("stream_url"):
                channels.append(current)

            attributes = parse_attributes(line)

            channel_name = (
                attributes.get("tvg-name")
                or line.split(",", 1)[-1].strip()
            )

            current = {
                "channel_id": attributes.get("tvg-id", ""),
                "channel_name": channel_name,
                "stream_url": "",
                "user_agent": "",
                "cookie": ""
            }

        elif current and line.startswith(
            "#KODIPROP:inputstream.adaptive.stream_headers="
        ):

            value = line.split("=", 1)[1]

            for header in value.split("&"):

                if "=" not in header:
                    continue

                key, val = header.split("=", 1)

                key = key.strip().lower()
                val = val.strip()

                if key == "user-agent":
                    current["user_agent"] = val

                elif key == "cookie":
                    current["cookie"] = val

        elif current and line.startswith(
            "#EXTVLCOPT:http-user-agent="
        ):

            current["user_agent"] = line.split("=", 1)[1].strip()

        elif current and line.startswith(
            "#EXTVLCOPT:http-cookie="
        ):

            current["cookie"] = line.split("=", 1)[1].strip()

        elif current and line.startswith("#EXTHTTP:"):

            try:
                http_data = json.loads(line.split(":", 1)[1])

                if http_data.get("cookie"):
                    current["cookie"] = http_data["cookie"]

            except (json.JSONDecodeError, TypeError):
                pass

        elif current and not line.startswith("#"):

            current["stream_url"] = line

    if current and current.get("stream_url"):
        channels.append(current)

    return channels


# ================= CHANNEL CHECK =================

def check_channel(channel):

    stream_url = channel.get("stream_url", "")
    cookie = channel.get("cookie", "")
    user_agent = channel.get("user_agent", "")

    final_url = build_final_url(stream_url, cookie)

    result = {
        "channel_id": channel.get("channel_id", ""),
        "channel_name": channel.get("channel_name", ""),
        "status": "failed",
        "http_code": None,
        "final_url": final_url
    }

    if not stream_url:

        result["error"] = "Missing stream URL"
        return result

    headers = {
        "User-Agent": user_agent or HEADERS["User-Agent"],
        "Accept": "*/*",
        "Connection": "keep-alive",
        "Range": "bytes=0-0"
    }

    if cookie:
        headers["Cookie"] = cookie

    try:

        response = requests.get(
            stream_url,
            headers=headers,
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True
        )

        result["http_code"] = response.status_code

        if 200 <= response.status_code < 300:

            result["status"] = "success"

        else:

            result["error"] = f"HTTP {response.status_code}"

        response.close()

    except requests.exceptions.RequestException as error:

        result["error"] = str(error)

    # Always retain original URL + channel-specific HDNEA token.
    result["final_url"] = final_url

    return result


# ================= MAIN =================

def main():

    content = download_m3u()

    if content is None:

        output = empty_output(
            "Unable to download Geo M3U playlist after all retries."
        )

        print(json.dumps(output, indent=2, ensure_ascii=False))
        sys.exit(1)

    channels = parse_m3u(content)

    total_channels = len(channels)

    if total_channels == 0:

        output = empty_output(
            "Playlist downloaded, but no channels were found."
        )

        print(json.dumps(output, indent=2, ensure_ascii=False))
        sys.exit(1)

    log(f"Total channels found: {total_channels}")
    log("Checking channel URLs...")

    results = [None] * total_channels

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

        future_to_index = {
            executor.submit(check_channel, channel): index
            for index, channel in enumerate(channels)
        }

        completed = 0

        for future in as_completed(future_to_index):

            index = future_to_index[future]

            try:

                results[index] = future.result()

            except Exception as error:

                channel = channels[index]

                results[index] = {
                    "channel_id": channel.get("channel_id", ""),
                    "channel_name": channel.get("channel_name", ""),
                    "status": "failed",
                    "http_code": None,
                    "final_url": build_final_url(
                        channel.get("stream_url", ""),
                        channel.get("cookie", "")
                    ),
                    "error": str(error)
                }

            completed += 1

            if completed % 25 == 0 or completed == total_channels:

                log(f"Checked {completed}/{total_channels}")

    successful_results = []
    failed_results = []

    for result in results:

        if result["status"] == "success":
            successful_results.append(result)

        else:
            failed_results.append(result)

    output = {
        "source_url": SOURCE_URL,
        "total_channels": total_channels,
        "successful_channels": len(successful_results),
        "failed_channels": len(failed_results),
        "timestamp": timestamp(),
        "successful_results": successful_results,
        "failed_results": failed_results
    }

    print(json.dumps(output, indent=2, ensure_ascii=False))

    log("--------------------------------")
    log(f"Total channels: {total_channels}")
    log(f"Successful: {len(successful_results)}")
    log(f"Failed: {len(failed_results)}")
    log("--------------------------------")


if __name__ == "__main__":
    main()
