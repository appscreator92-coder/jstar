
from datetime import datetime, timezone, timedelta
import json
import requests

SOURCE_URL = "https://raw.githubusercontent.com/qwerty180506/json/refs/heads/main/sportsbiscuit.json"
OUTPUT_FILE = "star1.json"

IST = timezone(timedelta(hours=5, minutes=30))

def transform_jtv_data():
    try:
        response = requests.get(
            SOURCE_URL,
            timeout=30,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        response.raise_for_status()
        data = response.json()

        results = data.get("successful_results", [])

        output_data = {
            "source_url": SOURCE_URL,
            "total_channels": data.get("total_channels", 0),
            "successful_channels": data.get("successful_channels", 0),
            "failed_channels": data.get("failed_channels", 0),
            "timestamp": datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"),
            "successful_results": results
        }

        with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
            json.dump(output_data, f, indent=4, ensure_ascii=False)

        print("Successfully generated star1.json")
        print(f"Total channels: {output_data['total_channels']}")
        print(f"Successful: {output_data['successful_channels']}")
        print(f"Failed: {output_data['failed_channels']}")
        print(f"Exported: {len(results)}")

        return True

    except Exception as e:
        print(f"Error: {e}")
        return False


if __name__ == "__main__":
    transform_jtv_data()
