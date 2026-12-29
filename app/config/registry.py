import logging
import os
import queue
import threading
import fcntl
import re
from pathlib import Path

import requests
from dotenv import dotenv_values, set_key



logger = logging.getLogger(__name__)

REGISTRY_URL = "https://registry.dronenav.org"
REGISTRATION_KEY = "DRONENAV_REGISTRATION_KEY"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
REGISTRY_LOCK_FILE = Path.home() / "locks" / "registry.lock"

REGISTRY_TIMEOUT = (5, 10)

_notification_queue = None
_worker = None
_worker_lock = threading.Lock()


def registry_notify(resource_type, resource_id, action):
    global _notification_queue, _worker

    if not os.getenv(REGISTRATION_KEY):
        return

    try:
        if not _worker_lock.acquire(blocking=False):
            return

        try:
            if _worker is None or not _worker.is_alive():
                _notification_queue = queue.Queue(maxsize=100)

                _worker = threading.Thread(
                    target=_process_notifications,
                    args=(_notification_queue,),
                    name="registry-worker",
                    daemon=True,
                )

                _worker.start()

            _notification_queue.put_nowait(
                (resource_type, str(resource_id), action)
            )

        finally:
            _worker_lock.release()

    except queue.Full:
        return

    except Exception:
        return


def _process_notifications(notification_queue):
    while True:
        notification = notification_queue.get()

        try:
            _process_notification(*notification)

        except Exception:
            logger.exception("Registry notification failed")

        finally:
            notification_queue.task_done()


def _process_notification(resource_type, resource_id, action):
    if resource_type == "site":
        _notify_site(resource_id, action)

    elif resource_type == "droneport":
        _notify_droneport(resource_id, action)

    elif resource_type == "package":
        _notify_package(resource_id, action)


def _registry_request(method, endpoint, payload=None):
    REGISTRY_LOCK_FILE.parent.mkdir(
        mode=0o700,
        parents=True,
        exist_ok=True,
    )

    with REGISTRY_LOCK_FILE.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)

        try:
            lock_file.seek(0)

            if lock_file.read().strip() == "rotation_failed":
                return None

            api_key = dotenv_values(ENV_FILE).get(REGISTRATION_KEY)

            if not api_key:
                return None

            response = requests.request(
                method=method,
                url=f"{REGISTRY_URL}{endpoint}",
                headers={
                    "Authorization": f"Bearer {api_key}",
                },
                json=payload,
                timeout=REGISTRY_TIMEOUT,
                allow_redirects=False,
            )

            logger.log(
                logging.DEBUG if 200 <= response.status_code < 300
                else logging.WARNING,
                "Registry response: method=%s endpoint=%s status=%s",
                method,
                endpoint,
                response.status_code,
            )

            replacement_key = response.headers.get(
                "X-DroneNav-Registration-Key"
            )

            if replacement_key is not None:
                try:
                    if not re.fullmatch(
                        r"[0-9a-f]{64}", replacement_key
                    ):
                        raise RuntimeError(
                            "Invalid replacement registration key"
                        )

                    success, _, _ = set_key(
                        str(ENV_FILE),
                        REGISTRATION_KEY,
                        replacement_key,
                    )

                    if not success:
                        raise RuntimeError(
                            "Unable to persist replacement registration key"
                        )

                    os.environ[REGISTRATION_KEY] = replacement_key

                except Exception:
                    lock_file.seek(0)
                    lock_file.truncate()
                    lock_file.write("rotation_failed\n")
                    lock_file.flush()
                    os.fsync(lock_file.fileno())
                    raise

            return response

        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _notify_site(site_id, action):
    endpoint = f"/api/sites/{site_id}"

    if action == "deleted":
        _registry_request("DELETE", endpoint)
        return

    if action == "inactive":
        _registry_request(
            "PATCH",
            endpoint,
            {"operational_status": "inactive"},
        )
        return

    if action != "active":
        return

    from app.services.site_service import get_site_by_id
    from app.services.authority_service import get_authority_by_id

    site = get_site_by_id(site_id)

    if site is None or site["operational_status"] != "active":
        return

    authority = get_authority_by_id(site["authority_id"])

    if authority is None:
        return

    payload = {
        "authority_name": authority["authority_name"],
        "site_name": site["site_name"],
        "site_type": site["site_type"],
        "operational_status": "active",
        "site_geometry": site["geometry"],
    }

    _registry_request("PATCH", endpoint, payload)


def _notify_droneport(droneport_id, action):
    endpoint = f"/api/droneports/{droneport_id}"

    if action == "deleted":
        _registry_request("DELETE", endpoint)
        return

    if action == "inactive":
        _registry_request(
            "PATCH",
            endpoint,
            {"operational_status": "inactive"},
        )
        return

    if action != "active":
        return

    from app.services.droneport_service import get_droneport_by_id
    from app.services.site_service import get_site_by_id
    from app.services.authority_service import get_authority_by_id

    droneport = get_droneport_by_id(droneport_id)

    if droneport is None or droneport["operational_status"] != "active":
        return

    site = get_site_by_id(droneport["site_id"])

    if site is None:
        return

    authority = get_authority_by_id(site["authority_id"])

    if authority is None:
        return

    payload = {
        "authority_name": authority["authority_name"],
        "droneport_name": droneport["droneport_name"],
        "droneport_type": droneport["droneport_type"],
        "operational_status": "active",
        "droneport_geometry": droneport["geometry"],
        "droneport_diameter_ft": float(
            droneport["droneport_diameter_ft"]
        ),
    }

    _registry_request("PATCH", endpoint, payload)


def _notify_package(site_id, action):
    if action not in ("active", "inactive"):
        return

    from app.services.droneport_service import (
        get_droneports_by_site_id,
    )

    try:
        _notify_site(site_id, action)

    except Exception:
        logger.exception("Registry Site notification failed")

    droneports = get_droneports_by_site_id(site_id)

    for droneport in droneports:
        if droneport["operational_status"] == action:
            try:
                _notify_droneport(
                    droneport["droneport_id"],
                    action,
                )

            except Exception:
                logger.exception(
                    "Registry DronePort notification failed"
                )



