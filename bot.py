import os
import time
import json
import logging
import requests
from collections import Counter

# SETTINGS
API_URL = "https://draw.ar-lottery01.com/WinGo/WinGo_30S/GetHistoryIssuePage.json"
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "@predibo")

STATE_FILE = "wingo_state.json"
ANALYSIS_SIZE = 200
CHECK_INTERVAL = 5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

session = requests.Session()


def fetch_history():
    response = session.get(
        API_URL,
        params={"page": 1, "size": 500},
        timeout=15
    )
    response.raise_for_status()
    data = response.json()

    records = []

    def scan(obj):
        if isinstance(obj, dict):
            issue = None
            number = None

            for key in ("issueNumber", "issue", "period", "issue_number"):
                if key in obj:
                    issue = obj[key]
                    break

            for key in ("number", "openNumber", "result", "open_number"):
                if key in obj:
                    number = obj[key]
                    break

            if issue is not None and number is not None:
                try:
                    n = int(str(number).strip())
                    if 0 <= n <= 9:
                        records.append({
                            "issue": str(issue),
                            "number": n
                        })
                except (ValueError, TypeError):
                    pass

            for value in obj.values():
                scan(value)

        elif isinstance(obj, list):
            for item in obj:
                scan(item)

    scan(data)

    unique = {}
    for item in records:
        unique[item["issue"]] = item

    return list(unique.values())


def get_prediction(history):
    numbers = [x["number"] for x in history[:ANALYSIS_SIZE]]

    if len(numbers) < 20:
        raise ValueError("Not enough history records")

    big = [n for n in numbers if n >= 5]
    small = [n for n in numbers if n < 5]

    # Overall frequency
    big_score = len(big) / len(numbers)
    small_score = len(small) / len(numbers)

    # Recent trend
    recent = numbers[:30]
    recent_big = sum(1 for n in recent if n >= 5)
    recent_small = len(recent) - recent_big

    big_score += (recent_big / len(recent)) * 0.30
    small_score += (recent_small / len(recent)) * 0.30

    # Transition pattern
    transitions = Counter()

    for i in range(len(numbers) - 1):
        previous = "BIG" if numbers[i + 1] >= 5 else "SMALL"
        current = "BIG" if numbers[i] >= 5 else "SMALL"
        transitions[previous] += 1
        transitions[(previous, current)] += 1

    last_side = "BIG" if numbers[0] >= 5 else "SMALL"
    next_big = transitions[(last_side, "BIG")]
    next_small = transitions[(last_side, "SMALL")]
    total = next_big + next_small

    if total:
        big_score += (next_big / total) * 0.20
        small_score += (next_small / total) * 0.20

    return "BIG" if big_score >= small_score else "SMALL"


def next_period(issue):
    try:
        return str(int(issue) + 1)
    except ValueError:
        raise ValueError(
            "Period format is not a simple number. "
            "Please verify the API's next-period format."
        )


def load_state():
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


def send_telegram(message):
    if not BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN environment variable missing")

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    response = session.post(
        url,
        data={
            "chat_id": CHANNEL_ID,
            "text": message
        },
        timeout=15
    )
    response.raise_for_status()

    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result}")


def main():
    logging.info("Wingo BIG/SMALL bot started")

    while True:
        try:
            history = fetch_history()

            if not history:
                logging.warning("No history received")
                time.sleep(CHECK_INTERVAL)
                continue

            latest_issue = history[0]["issue"]
            state = load_state()

            if state.get("last_issue") == latest_issue:
                time.sleep(CHECK_INTERVAL)
                continue

            prediction = get_prediction(history)
            target_period = next_period(latest_issue)

            message = (
                "🎯 WINGO 30S PREDICTION\n\n"
                f"Period: {target_period}\n\n"
                f"Prediction: {prediction}"
            )

            send_telegram(message)

            state["last_issue"] = latest_issue
            save_state(state)

            logging.info(
                "Prediction sent: %s | Period: %s",
                prediction,
                target_period
            )

        except Exception as e:
            logging.exception("Bot error: %s", e)

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
