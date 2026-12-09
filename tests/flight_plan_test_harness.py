import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import requests


API_BASE_URL = "https://api.dronenav.org"


def main():
    parser = argparse.ArgumentParser(
        description="DroneNav Flight Plan Test Harness"
    )

    parser.add_argument(
        "payload_file",
        help="Path to Flight Plan JSON payload"
    )

    parser.add_argument(
        "--departure-delay",
        type=int,
        default=120,
        help="Departure delay in seconds (default: 120)"
    )

    parser.add_argument(
        "--subscribe",
        action="store_true",
        help="Subscribe to Flight Plan lifecycle notifications"
    )

    args = parser.parse_args()

    with open(args.payload_file, encoding="utf-8") as file:
        payload = json.load(file)

    payload["flight_plan_id"] = str(uuid4())

    departure_datetime = (
        datetime.now(timezone.utc)
        + timedelta(seconds=args.departure_delay)
    )

    payload["requested_departure_datetime"] = (
        departure_datetime.isoformat()
    )

    payload.pop("subscribers", None)

    if args.subscribe:
        payload["subscribers"] = [
            {
                "subscriber_name": "test_harness",
                "callback_url": (
                    f"{API_BASE_URL}"
                    "/tests/flight-plan-status-callback"
                ),
            }
        ]

    print("Submitting Flight Plan:")
    print(json.dumps(payload, indent=4))

    try:
        response = requests.post(
            f"{API_BASE_URL}/api/flight-executions",
            json=payload,
            timeout=60,
        )
    except requests.RequestException as exc:
        print(f"Submission failed: {exc}", file=sys.stderr)
        return 1

    print(f"\nHTTP Status: {response.status_code}")

    try:
        print(json.dumps(response.json(), indent=4))
    except ValueError:
        print(response.text)

    return 0 if response.status_code == 201 else 1


if __name__ == "__main__":
    sys.exit(main())

