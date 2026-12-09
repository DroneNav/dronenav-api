"""Application-independent Flight Plan lifecycle notifications."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from queue import Queue, Full
from threading import Lock, Thread
from time import monotonic, sleep

import requests

from app.models.flight_execution_model import (
    select_flight_plan_notification_context,
)
from app.models.flight_plan_subscription_model import (
    select_flight_plan_subscriptions,
)


LOGGER = logging.getLogger(__name__)
_NOTIFICATION_QUEUE = Queue(maxsize=100)
_WORKER_LOCK = Lock()
_NOTIFICATION_WORKER = None


def _get_notification_context(flight_execution_id):
    context = select_flight_plan_notification_context(
        flight_execution_id
    )

    if context is None:
        LOGGER.warning(
            "Flight Plan notification context not found: execution=%s",
            flight_execution_id,
        )
        return None

    subscriptions = select_flight_plan_subscriptions(
        context["flight_plan_id"]
    )

    return {
        "flight_plan_id": str(context["flight_plan_id"]),
        "root_flight_execution_id": str(
            context["root_flight_execution_id"]
        ),
        "subscriptions": subscriptions,
    }


def _get_subscriber_callback_token(subscriber_name):
    environment_variable = (
        f"{subscriber_name.upper()}_STATUS_CALLBACK_TOKEN"
    )

    callback_token = os.getenv(environment_variable)

    if not callback_token:
        LOGGER.error(
            "Flight Plan callback token not configured: subscriber=%s",
            subscriber_name,
        )
        return None

    return callback_token


def _deliver_notification(
    subscriber,
    flight_execution_id,
    status,
    occurred_at,
):
    subscriber_name = subscriber["subscriber_name"]
    callback_url = subscriber["callback_url"]

    callback_token = _get_subscriber_callback_token(
        subscriber_name
    )

    if not callback_token:
        return

    try:
        response = requests.post(
            callback_url,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "X-DroneNav-Callback-Token": callback_token,
            },
            json={
                "flight_execution_id": flight_execution_id,
                "status": status,
                "occurred_at": occurred_at,
            },
            timeout=10,
            allow_redirects=False,
        )

        if not 200 <= response.status_code < 300:
            LOGGER.error(
                "Flight Plan notification failed: "
                "subscriber=%s execution=%s status=%s "
                "http_status=%s",
                subscriber_name,
                flight_execution_id,
                status,
                response.status_code,
            )
            return

        LOGGER.info(
            "Flight Plan notification succeeded: "
            "subscriber=%s execution=%s status=%s",
            subscriber_name,
            flight_execution_id,
            status,
        )

    except requests.RequestException:
        LOGGER.error(
            "Flight Plan notification delivery failed: "
            "subscriber=%s execution=%s status=%s",
            subscriber_name,
            flight_execution_id,
            status,
        )


def _process_notification(
    flight_execution_id,
    status,
    occurred_at,
):
    try:
        context = _get_notification_context(
            flight_execution_id
        )

        if context is None:
            return

        for subscriber in context["subscriptions"]:
            try:
                _deliver_notification(
                    subscriber,
                    context["root_flight_execution_id"],
                    status,
                    occurred_at,
                )

            except Exception:
                LOGGER.exception(
                    "Flight Plan subscriber notification failed: "
                    "subscriber=%s execution=%s status=%s",
                    subscriber["subscriber_name"],
                    flight_execution_id,
                    status,
                )

    except Exception:
        LOGGER.exception(
            "Flight Plan notification processing failed: "
            "execution=%s status=%s",
            flight_execution_id,
            status,
        )

def _notification_worker():
    while True:
        notification = _NOTIFICATION_QUEUE.get()

        try:
            _process_notification(*notification)

        finally:
            _NOTIFICATION_QUEUE.task_done()


def _ensure_notification_worker():
    global _NOTIFICATION_WORKER

    with _WORKER_LOCK:
        if (
            _NOTIFICATION_WORKER is None
            or not _NOTIFICATION_WORKER.is_alive()
        ):
            _NOTIFICATION_WORKER = Thread(
                target=_notification_worker,
                name="flight-plan-notification",
                daemon=True,
            )

            _NOTIFICATION_WORKER.start()


def notify_flight_plan_status(
    flight_execution_id: str,
    status: str,
) -> None:
    """Queue a Flight Plan lifecycle notification."""

    try:
        occurred_at = (
            datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )

        _ensure_notification_worker()

        _NOTIFICATION_QUEUE.put_nowait(
            (
                str(flight_execution_id),
                status,
                occurred_at,
            )
        )

    except Full:
        LOGGER.error(
            "Flight Plan notification queue full: "
            "execution=%s status=%s",
            flight_execution_id,
            status,
        )

    except Exception:
        LOGGER.exception(
            "Unable to queue Flight Plan notification: "
            "execution=%s status=%s",
            flight_execution_id,
            status,
        )


def drain_pending_notifications(
    timeout_seconds: float = 15.0,
) -> None:
    """Allow pending notifications to finish before process exit."""

    deadline = monotonic() + timeout_seconds

    while _NOTIFICATION_QUEUE.unfinished_tasks:
        remaining = deadline - monotonic()

        if remaining <= 0:
            LOGGER.warning(
                "Flight Plan notification drain timed out: "
                "unfinished=%s",
                _NOTIFICATION_QUEUE.unfinished_tasks,
            )
            return

        sleep(min(0.1, remaining))

