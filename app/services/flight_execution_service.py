"""
DroneNav - Drone Navigation Network System
Copyright (C) 2026 DroneNav Project

This file is part of DroneNav.

DroneNav is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as
published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version.

DroneNav is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with DroneNav. If not, see https://www.gnu.org/licenses/.

Project:
DroneNav - Drone Navigation Network System

Repository:
https://github.com/DroneNav

License:
GNU Affero General Public License v3.0 (AGPL-3.0-or-later)

Purpose:
Flight Execution API business rules layer implementation source file.

Author:
DroneNav Project Contributors

Created:
2026-07-08

Notes:
This software is intended to support drone navigation,
route planning, corridor management, and airspace safety
operations. All operational use remains the responsibility
of the aircraft operator and applicable regulatory authorities.
"""

from app.models.flight_band_model import select_active_flight_band_records_by_class

from app.services.geospatial_validation_service import (
    validate_operational_geospatial_data,
)
from app.services.tfr_availability_service import (
    get_scheduled_flight_tfr_conflicts,
)
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.parse import urlsplit

from app.config.constants import (
    EXECUTION_STATUS_ACTIVE,
    EXECUTION_STATUS_HOLDING,
    VALID_FLIGHT_CLASSES,
    PREFLIGHT_DURATION_SECONDS,
)

from app.models.droneport_model import select_droneport
from app.models.flight_execution_model import (
    insert_flight_execution_record,
    select_flight_execution_by_flight_plan,
    claim_scheduled_flight_execution,
    release_scheduled_flight_execution,
    release_child_flight_execution,
    resume_via_flight_execution,
    cancel_flight_execution,
    claim_reusable_flight_execution,
    select_flight_executions,
    select_flight_execution,
    select_flight,
    select_next_flight_execution,
    select_resumable_flight_execution_by_flight_plan,
    select_root_flight_execution_id,
    update_flight_execution_route_segment_index,
)
from app.models.flight_plan_subscription_model import (
    insert_flight_plan_subscription,
    select_flight_plan_subscriptions,
)
from app.models.site_model import select_site
from app.config.database import engine

from app.services.timezone_service import (
    resolve_droneport_timezone,
    resolve_site_timezone,
)

from app.models.route_model import select_route
from app.navproxy.tooling.route_duration import (
    estimate_route_duration_seconds,
)

import subprocess
import sys
import os
import fcntl

import logging


logger = logging.getLogger(__name__)


def next_sitl_connection():
    endpoints = [
        endpoint.strip()
        for endpoint in os.environ["DRONENAV_SITL_ENDPOINTS"].split(",")
    ]

    if not endpoints or any(not endpoint for endpoint in endpoints):
        raise ValueError("Invalid SITL endpoint configuration.")

    peripheral_configuration = os.environ.get(
        "DRONENAV_PERIPHERAL_ENDPOINTS"
    )

    peripheral_endpoints = None

    if peripheral_configuration is not None:
        peripheral_endpoints = [
            endpoint.strip()
            for endpoint in peripheral_configuration.split(",")
        ]

        if any(not endpoint for endpoint in peripheral_endpoints):
            raise ValueError("Invalid peripheral endpoint configuration.")

        if len(endpoints) != len(peripheral_endpoints):
            raise ValueError(
                "SITL and peripheral endpoint counts must match."
            )

        all_endpoints = endpoints + peripheral_endpoints

        if len(set(all_endpoints)) != len(all_endpoints):
            raise ValueError(
                "SITL and peripheral endpoints must be unique."
            )

    state_path = os.path.join(
        os.path.dirname(
            os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            )
        ),
        "tmp",
        "dronenav_sitl_sequence",
    )

    with open(state_path, "a+", encoding="utf-8") as state_file:
        fcntl.flock(state_file, fcntl.LOCK_EX)
        try:
            state_file.seek(0)
            current = state_file.read().strip()
            sequence = int(current) if current else 0

            index = sequence % len(endpoints)

            connection = endpoints[index]

            peripheral_connection = (
                peripheral_endpoints[index]
                if peripheral_endpoints is not None
                else None
            )

            state_file.seek(0)
            state_file.truncate()
            state_file.write(str(sequence + 1))
            state_file.flush()

            return connection, peripheral_connection

        finally:
            fcntl.flock(state_file, fcntl.LOCK_UN)


def _validate_flight_plan_subscriptions(subscribers):
    errors = []

    if not isinstance(subscribers, list):
        return [
            {
                "field": "subscribers",
                "code": "invalid_subscribers",
                "message": "Subscribers must be a list.",
            }
        ]

    subscriber_names = set()

    for index, subscriber in enumerate(subscribers):
        field = f"subscribers[{index}]"

        if not isinstance(subscriber, dict):
            errors.append({
                "field": field,
                "code": "invalid_subscriber",
                "message": "Subscriber must be a JSON object.",
            })
            continue

        subscriber_name = subscriber.get("subscriber_name")
        callback_url = subscriber.get("callback_url")

        if (
            not isinstance(subscriber_name, str)
            or not subscriber_name.strip()
            or subscriber_name != subscriber_name.strip()
            or len(subscriber_name) > 64
        ):
            errors.append({
                "field": f"{field}.subscriber_name",
                "code": "invalid_subscriber_name",
                "message": "A valid subscriber name is required.",
            })
        elif subscriber_name.casefold() in subscriber_names:
            errors.append({
                "field": f"{field}.subscriber_name",
                "code": "duplicate_subscriber",
                "message": "Duplicate subscriber names are not permitted.",
            })
        else:
            subscriber_names.add(subscriber_name.casefold())

        valid_url = False

        if isinstance(callback_url, str) and callback_url:
            try:
                parsed_url = urlsplit(callback_url)

                valid_url = (
                    parsed_url.scheme == "https"
                    and bool(parsed_url.hostname)
                    and parsed_url.username is None
                    and parsed_url.password is None
                    and not parsed_url.fragment
                    and not any(
                        character.isspace()
                        or ord(character) < 32
                        or ord(character) == 127
                        for character in callback_url
                    )
                    and "\\" not in callback_url
                )

                # Validate the port, if explicitly supplied.
                parsed_url.port

            except ValueError:
                valid_url = False

        if not valid_url:
            errors.append({
                "field": f"{field}.callback_url",
                "code": "invalid_callback_url",
                "message": "A valid HTTPS callback URL is required.",
            })

    return errors


def create_flight_execution(data):
    if isinstance(data, list):
        return _create_multi_flight_execution(data)

    return _create_single_flight_execution(data)


def _create_multi_flight_execution(data):
    if not data:
        return rejected_response([
            {
                "field": None,
                "code": "invalid_payload",
                "message": (
                    "Multi-Flight Execution submission must contain "
                    "at least one Flight Execution."
                ),
            }
        ])

    if not all(isinstance(item, dict) for item in data):
        return rejected_response([
            {
                "field": None,
                "code": "invalid_payload",
                "message": (
                    "Each Flight Execution submission must be "
                    "a JSON object."
                ),
            }
        ])

    flight_plan_ids = {
        str(item.get("flight_plan_id"))
        for item in data
        if item.get("flight_plan_id") not in (None, "")
    }

    if len(flight_plan_ids) != 1:
        return rejected_response([
            {
                "field": "flight_plan_id",
                "code": "invalid_multi_flight_structure",
                "message": (
                    "All Flight Executions in a multi-flight "
                    "submission must belong to the same Flight Plan."
                ),
            }
        ])

    flight_plan_id = next(iter(flight_plan_ids))

    existing_record = select_flight_execution_by_flight_plan(
        flight_plan_id
    )

    if existing_record is not None:
        return accepted_response(
            existing_record,
            status_code=200,
        )

    validation_errors = []
    prepared_flight_executions = []

    subscribers = data[0].get("subscribers", [])

    validation_errors.extend(
        _validate_flight_plan_subscriptions(subscribers)
    )

    for index, flight_execution_data in enumerate(data[1:], start=1):
        if "subscribers" in flight_execution_data:
            validation_errors.append({
                "field": f"[{index}].subscribers",
                "code": "invalid_subscription_placement",
                "message": (
                    "Subscriptions must be specified only "
                    "in the root Flight Execution submission."
                ),
            })

    for index, flight_execution_data in enumerate(data):

        operational_timezone = resolve_operational_timezone(
            flight_execution_data
        )

        if operational_timezone is None:
            validation_errors.append({
                "field": "origin_site_id",
                "code": "operational_timezone_unavailable",
                "message": (
                    "The operational timezone could not be resolved "
                    "from the departure DronePort or origin Site."
                ),
            })
            continue

        errors = validate_flight_execution_submission(
            flight_execution_data,
            operational_timezone,
            deferred_departure=(index > 0),
        )

        validation_errors.extend(errors)

        if errors:
            continue

        requested_departure_datetime = _parse_requested_departure_datetime(
            flight_execution_data.get("requested_departure_datetime")
        )

        matching_flight_band = None

        if requested_departure_datetime is not None:
            active_flight_bands = (
                select_active_flight_band_records_by_class(
                    flight_execution_data["flight_class"]
                )
            )

            matching_flight_band = get_matching_flight_band(
                requested_departure_datetime,
                operational_timezone,
                active_flight_bands,
            )

        prepared_flight_executions.append(
            (
                flight_execution_data,
                operational_timezone,
                requested_departure_datetime,
                matching_flight_band,
            )
        )

    if validation_errors:
        return rejected_response(validation_errors)

    root_flight_execution = None

    with engine.begin() as connection:
        for index, (
            flight_execution_data,
            operational_timezone,
            requested_departure_datetime,
            matching_flight_band,
        ) in enumerate(prepared_flight_executions):
            root_flight_execution_id = (
                None
                if index == 0
                else root_flight_execution["flight_execution_id"]
            )

            flight_execution = _create_flight_execution_record(
                connection,
                flight_execution_data,
                operational_timezone,
                requested_departure_datetime,
                matching_flight_band,
                root_flight_execution_id=root_flight_execution_id,
            )

            if index == 0:
                root_flight_execution = flight_execution

        for subscriber in subscribers:
            insert_flight_plan_subscription(
                connection=connection,
                flight_plan_id=flight_plan_id,
                subscriber_name=subscriber["subscriber_name"],
                callback_url=subscriber["callback_url"],
            )


    return accepted_response(
        root_flight_execution,
        status_code=201,
    )


def _create_single_flight_execution(data):
    if not isinstance(data, dict):
        return rejected_response([
            {
                "field": None,
                "code": "invalid_payload",
                "message": (
                    "Flight Execution submission must be a JSON object."
                ),
            }
        ])

    flight_plan_id = data.get("flight_plan_id")

    # A Flight Plan may have only one root
    # Flight Execution Record.
    if flight_plan_id not in (None, ""):
        existing_record = (
            select_flight_execution_by_flight_plan(
                str(flight_plan_id)
            )
        )

        if existing_record is not None:
            return accepted_response(
                existing_record,
                status_code=200,
            )

    if data.get("force_reject") is True:
        return rejected_response([
            {
                "field": "flight_class",
                "code": "flight_band_unavailable",
                "message": (
                    "No active Flight Band is available for this "
                    "flight class at the requested execution time."
                ),
            }
        ])

    operational_timezone = resolve_operational_timezone(data)

    if operational_timezone is None:
        return rejected_response([
            {
                "field": "origin_site_id",
                "code": "operational_timezone_unavailable",
                "message": (
                    "The operational timezone could not be resolved "
                    "from the departure DronePort or origin Site."
                ),
            }
        ])

    errors = validate_flight_execution_submission(data, operational_timezone)

    subscribers = data.get("subscribers", [])

    errors.extend(
        _validate_flight_plan_subscriptions(subscribers)
    )

    if errors:
        return rejected_response(errors)

    requested_departure_datetime = None

    if data["requested_departure_datetime"] is not None:
        requested_departure_datetime = (
            _parse_requested_departure_datetime(
                data["requested_departure_datetime"]
            )
        )

    matching_flight_band = None

    if requested_departure_datetime is not None:
        active_flight_bands = (
            select_active_flight_band_records_by_class(
                data["flight_class"]
            )
        )

        matching_flight_band = get_matching_flight_band(
            requested_departure_datetime,
            operational_timezone,
            active_flight_bands,
        )

    with engine.begin() as connection:
        flight_execution = _create_flight_execution_record(
            connection=connection,
            data=data,
            operational_timezone=operational_timezone,
            requested_departure_datetime=(
                requested_departure_datetime
            ),
            matching_flight_band=matching_flight_band,
        )

        for subscriber in subscribers:
            insert_flight_plan_subscription(
                connection=connection,
                flight_plan_id=flight_plan_id,
                subscriber_name=subscriber["subscriber_name"],
                callback_url=subscriber["callback_url"],
            )

    return accepted_response(
        flight_execution,
        status_code=201,
    )


def _create_flight_execution_record(
    connection,
    data,
    operational_timezone,
    requested_departure_datetime,
    matching_flight_band,
    root_flight_execution_id=None,
):
    flight_execution_data = {
        "flight_plan_id": str(data["flight_plan_id"]),
        "root_flight_execution_id": root_flight_execution_id,
        "authority_id": str(data["authority_id"]),
        "aviator_id": str(data["aviator_id"]),
        "aircraft_id": str(data["aircraft_id"]),
        "flight_calibration": data.get("flight_calibration", False),
        "flight_class": data["flight_class"],
        "origin_site_id": str(data["origin_site_id"]),
        "destination_site_id": str(
            data["destination_site_id"]
        ),
        "destination_type": data["destination_type"],
        "drop_address_id": (
            str(data["drop_address_id"])
            if data["drop_address_id"] is not None
            else None
        ),
        "departure_droneport_id": (
            str(data["departure_droneport_id"])
            if data["departure_droneport_id"] is not None
            else None
        ),
        "arrival_droneport_id": (
            str(data["arrival_droneport_id"])
            if data["arrival_droneport_id"] is not None
            else None
        ),
        "requested_departure_datetime":
            requested_departure_datetime,
        "flight_termination_datetime": None,
        "operational_timezone": operational_timezone,
        "execution_status": (
            EXECUTION_STATUS_ACTIVE
            if root_flight_execution_id is None
            else EXECUTION_STATUS_HOLDING
        ),
        "route_ids": [
            str(route_id)
            for route_id in data["flight_path_ids"]
        ],
    }

    if flight_execution_data["destination_type"] == "drop_address":
        outbound_route_ids = flight_execution_data["route_ids"]
        flight_execution_data["route_ids"] = (
            outbound_route_ids + list(reversed(outbound_route_ids))
        )

    planned_route_occupancy = []

    if requested_departure_datetime is not None:
        planned_route_occupancy = (
            build_planned_route_occupancy(
                route_ids=flight_execution_data["route_ids"],
                flight_band_id=matching_flight_band[
                    "flight_band_id"
                ],
                commanded_cruise_speed_ft_s=matching_flight_band[
                    "commanded_cruise_speed_ft_s"
                ],
                aircraft_id=flight_execution_data[
                    "aircraft_id"
                ],
                requested_departure_datetime=(
                    requested_departure_datetime
                ),
            )
        )

    flight_execution = insert_flight_execution_record(
        connection,
        flight_execution_data,
        planned_route_occupancy=planned_route_occupancy,
    )

    return flight_execution


def validate_flight_execution_submission(
    data,
    operational_timezone,
    *,
    deferred_departure=False,
):
    errors = []

    required_fields = [
        "flight_plan_id",
        "authority_id",
        "aviator_id",
        "aircraft_id",
        "flight_class",
        "origin_site_id",
        "destination_site_id",
        "requested_departure_datetime",
        "departure_droneport_id",
        "arrival_droneport_id",
        "flight_path_ids",
        "submitted_by",
        "destination_type",
        "drop_address_id",
    ]

    for field in required_fields:
        if field not in data:
            errors.append({
                "field": field,
                "code": "missing_required_field",
                "message": f"Missing required field: {field}.",
            })

    # Later validation accesses required dictionary keys directly.
    if errors:
        return errors

    destination_type = data["destination_type"]
    drop_address_id = data["drop_address_id"]

    if destination_type not in ("droneport", "drop_address"):
        errors.append({
            "field": "destination_type",
            "code": "invalid_destination_type",
            "message": (
                "destination_type must be droneport or drop_address."
            ),
        })

    if destination_type == "drop_address" and not drop_address_id:
        errors.append({
            "field": "drop_address_id",
            "code": "missing_required_field",
            "message": (
                "drop_address_id is required for Drop Address flights."
            ),
        })

    if data["flight_class"] not in VALID_FLIGHT_CLASSES:
        errors.append({
            "field": "flight_class",
            "code": "invalid_flight_class",
            "message": "flight_class is not valid.",
        })

    active_flight_bands = (
        select_active_flight_band_records_by_class(
            data["flight_class"]
        )
    )

    if not active_flight_bands:
        errors.append({
            "field": "flight_class",
            "code": "flight_band_unavailable",
            "message": (
                "No active Flight Band is available for this "
                "flight class."
            ),
        })
    else:
        departure_error = (
            validate_requested_departure_datetime(
                data["requested_departure_datetime"],
                operational_timezone,
                active_flight_bands,
            )
        )

        if departure_error:
            errors.append(departure_error)

    nullable_fields = [
        "requested_departure_datetime",
        "departure_droneport_id",
        "arrival_droneport_id",
    ]

    for field in nullable_fields:
        if data[field] == "":
            errors.append({
                "field": field,
                "code": "invalid_null_value",
                "message": (
                    f"{field} must be null or a valid value, "
                    "not an empty string."
                ),
            })

    if not isinstance(data["flight_path_ids"], list):
        errors.append({
            "field": "flight_path_ids",
            "code": "invalid_list",
            "message": "flight_path_ids must be an array.",
        })
    else:
        for route_id in data["flight_path_ids"]:
            if route_id in ("", None):
                errors.append({
                    "field": "flight_path_ids",
                    "code": "invalid_route_id",
                    "message": (
                        "flight_path_ids must contain only "
                        "non-empty Route IDs."
                    ),
                })

    # Do not evaluate flight structure until the basic payload
    # values and flight_path_ids type have been validated.
    if errors:
        return errors

    requested_departure_datetime = (
        _parse_requested_departure_datetime(
            data["requested_departure_datetime"]
        )
    )
    departure_droneport_id = data[
        "departure_droneport_id"
    ]
    arrival_droneport_id = data[
        "arrival_droneport_id"
    ]
    flight_path_ids = data["flight_path_ids"]

    # A reusable execution cannot prescribe droneports or a route.
    if (
        requested_departure_datetime is None
        and not deferred_departure
    ):
        if departure_droneport_id is not None:
            errors.append({
                "field": "departure_droneport_id",
                "code": "invalid_reusable_flight_structure",
                "message": (
                    "departure_droneport_id must be null when "
                    "requested_departure_datetime is null."
                ),
            })

        if arrival_droneport_id is not None:
            errors.append({
                "field": "arrival_droneport_id",
                "code": "invalid_reusable_flight_structure",
                "message": (
                    "arrival_droneport_id must be null when "
                    "requested_departure_datetime is null."
                ),
            })

        if flight_path_ids:
            errors.append({
                "field": "flight_path_ids",
                "code": "invalid_reusable_flight_structure",
                "message": (
                    "flight_path_ids must be an empty array when "
                    "requested_departure_datetime is null."
                ),
            })

    # A scheduled execution must prescribe both droneports
    # and at least one Route.
    elif (
        requested_departure_datetime is not None
        or deferred_departure
    ):
        if departure_droneport_id is None:
            errors.append({
                "field": "departure_droneport_id",
                "code": "missing_scheduled_flight_field",
                "message": (
                    "departure_droneport_id is required when "
                    "requested_departure_datetime is provided."
                ),
            })

        if arrival_droneport_id is None and destination_type == "droneport":
            errors.append({
                "field": "arrival_droneport_id",
                "code": "missing_scheduled_flight_field",
                "message": (
                    "arrival_droneport_id is required when "
                    "requested_departure_datetime is provided."
                ),
            })

        if not flight_path_ids:
            errors.append({
                "field": "flight_path_ids",
                "code": "missing_scheduled_flight_field",
                "message": (
                    "flight_path_ids must contain at least one "
                    "Route when requested_departure_datetime "
                    "is provided."
                ),
            })

    # Do not perform database relationship validation when the
    # Flight Execution structure is invalid.
    if errors:
        return errors

    geospatial_errors = (
        validate_operational_geospatial_data(data)
    )
    errors.extend(geospatial_errors)

    if errors:
        return errors

    if requested_departure_datetime is not None:
        tfr_conflicts = (
            get_scheduled_flight_tfr_conflicts(
                data,
                requested_departure_datetime,
            )
        )

        if tfr_conflicts:
            errors.append({
                "field": "flight_path_ids",
                "code": "tfr_conflict",
                "message": (
                    "Flight Plan conflicts with an applicable "
                    "FAA Temporary Flight Restriction."
                ),
                "tfr_conflicts": tfr_conflicts,
            })

    return errors

def build_planned_route_occupancy(
    *,
    route_ids,
    flight_band_id,
    commanded_cruise_speed_ft_s,
    aircraft_id,
    requested_departure_datetime,
):
    planned_entry_time = (
        requested_departure_datetime
        + timedelta(
            seconds=PREFLIGHT_DURATION_SECONDS
        )
    )

    occupancy_rows = []

    for sequence_number, route_id in enumerate(route_ids, start=1):
        route = select_route(route_id)

        duration_seconds = (
            estimate_route_duration_seconds(route, commanded_cruise_speed_ft_s)
        )

        planned_exit_time = (
            planned_entry_time
            + timedelta(seconds=duration_seconds)
        )

        occupancy_rows.append(
            {
                "route_id": route_id,
                "sequence_number": sequence_number,
                "flight_band_id": flight_band_id,
                "aircraft_id": aircraft_id,
                "planned_entry_time": planned_entry_time,
                "planned_exit_time": planned_exit_time,
            }
        )

        planned_entry_time = planned_exit_time

    return occupancy_rows


def accepted_response(
    flight_execution,
    status_code=201,
):
    return {
        "status": "accepted",
        "message": "Flight plan accepted.",
        "flight_execution_record_id": str(
            flight_execution["flight_execution_id"]
        ),
        "flight_plan_status": "submitted",
    }, status_code


def rejected_response(errors):

    return {
        "status": "rejected",
        "message": "Flight plan rejected.",
        "flight_plan_status": "draft",
        "errors": errors,
    }, 422


def get_matching_flight_band(
    requested_datetime,
    operational_timezone,
    active_flight_bands,
):
    for flight_band in active_flight_bands:
        if _requested_departure_matches_band(
            requested_datetime,
            operational_timezone,
            flight_band,
        ):
            return flight_band

    return None


def validate_requested_departure_datetime(
    requested_departure_datetime,
    operational_timezone,
    active_flight_bands,
):
    """
    Validate an optional requested departure against active Flight Bands.

    A null value means no specific departure time was requested. The Flight
    Execution may be scheduled whenever an active Flight Band permits it.
    """

    if requested_departure_datetime is None:
        return None

    requested_datetime = _parse_requested_departure_datetime(
        requested_departure_datetime
    )

    if requested_datetime is None:
        return {
            "field": "requested_departure_datetime",
            "code": "invalid_departure_datetime",
            "message": (
                "requested_departure_datetime must be a valid "
                "ISO 8601 datetime with a timezone offset."
            ),
        }

    matching_flight_band = get_matching_flight_band(
        requested_datetime,
        operational_timezone,
        active_flight_bands,
    )

    if matching_flight_band is not None:
        return None

    return {
        "field": "requested_departure_datetime",
        "code": "outside_flight_band_window",
        "message": (
            "The requested departure datetime is outside every active "
            "Flight Band window for this flight class."
        ),
    }


def resolve_operational_timezone(data):
    departure_droneport_id = data.get("departure_droneport_id")

    if departure_droneport_id is not None:
        droneport = select_droneport(departure_droneport_id)

        if droneport is None:
            return None

        return resolve_droneport_timezone(droneport)

    origin_site_id = data.get("origin_site_id")

    if not origin_site_id:
        return None

    site = select_site(origin_site_id)

    if site is None:
        return None

    return resolve_site_timezone(site)


def _parse_requested_departure_datetime(value):
    if not isinstance(value, str):
        return None

    normalized_value = value.strip()

    if not normalized_value:
        return None

    # Python 3.11 accepts ISO 8601 offsets through fromisoformat().
    # Normalize a trailing Z to the equivalent UTC offset.
    if normalized_value.endswith("Z"):
        normalized_value = normalized_value[:-1] + "+00:00"

    try:
        parsed_datetime = datetime.fromisoformat(normalized_value)
    except ValueError:
        return None

    # Require an aware datetime so its meaning is unambiguous when converted
    # into the operational timezone of the Flight Execution.
    if (
        parsed_datetime.tzinfo is None
        or parsed_datetime.utcoffset() is None
    ):
        return None

    return parsed_datetime


def _requested_departure_matches_band(
    requested_datetime,
    operational_timezone,
    flight_band,
):
    try:
        operational_timezone_info = ZoneInfo(
            operational_timezone
        )
    except ZoneInfoNotFoundError:
        return False

    local_datetime = requested_datetime.astimezone(
        operational_timezone_info 
    )

    day_of_week = _to_flight_band_day_of_week(local_datetime)

    allowed_days = {
        int(day)
        for day in flight_band["days"]
    }

    if day_of_week not in allowed_days:
        return False

    requested_time = local_datetime.time().replace(
        second=0,
        microsecond=0,
        tzinfo=None,
    )

    start_time = flight_band["start_time"]
    end_time = flight_band["end_time"]

    return start_time <= requested_time <= end_time


def _to_flight_band_day_of_week(value):
    """
    Convert Python weekday numbering to DroneNav numbering.

    Python:
        Monday = 0
        Sunday = 6

    DroneNav:
        Sunday = 0
        Monday = 1
        Saturday = 6
    """

    return (value.weekday() + 1) % 7

# ----------------------------------------------------------------------
# NAVProxy Launcher
# ----------------------------------------------------------------------

def launch_navproxy(
    flight_execution_id,
    flight_id,
    execution_mode="scheduled",
    navproxy_fc_mode=None,
    connection_string=None,
):
    """
    Launch NAVProxy as a separate process.
    """

    logger.info(
        "Launching NAVProxy: execution=%s flight=%s",
        flight_execution_id,
        flight_id,
    )

    navproxy_project_dir = os.environ["NAVPROXY_PROJECT_DIR"]

    navproxy_log_path = os.environ.get(
        "NAVPROXY_LOG_PATH",
        os.path.expanduser("~/logs/navproxy.log"),
    )

    child_env = os.environ.copy()

    if navproxy_fc_mode is not None:
        child_env["NAVPROXY_FC_MODE"] = navproxy_fc_mode

    peripheral_connection_string = os.environ.get(
        "DRONENAV_PERIPHERAL_CONNECTION"
    )

    if os.environ.get("DRONENAV_SITL_ENDPOINTS"):
        (
            connection_string,
            peripheral_connection_string,
        ) = next_sitl_connection()

    if connection_string is not None:
        child_env["DRONENAV_MAVLINK_CONNECTION"] = connection_string

    if peripheral_connection_string is not None:
        child_env["DRONENAV_PERIPHERAL_CONNECTION"] = (
            peripheral_connection_string
        )
    else:
        child_env.pop("DRONENAV_PERIPHERAL_CONNECTION", None)

    with open(navproxy_log_path, "a", encoding="utf-8") as log_file:
        subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-m",
                "app.navproxy",
                "--flight-execution-id",
                str(flight_execution_id),
                "--flight-id",
                str(flight_id),
                "--execution-mode",
                execution_mode,
            ],
            cwd=navproxy_project_dir,
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


# ----------------------------------------------------------------------
# Flight Launch
# ----------------------------------------------------------------------
def launch_scheduled_flight_execution(
    flight_execution_id,
    aviator_id,
    aircraft_id,
    navproxy_fc_mode=None,
):
    flight = claim_scheduled_flight_execution(
        flight_execution_id,
        aviator_id,
        aircraft_id,
    )

    if flight is None:
        return {
            "status": "rejected",
            "message": (
                "Flight Execution could not be launched. "
                "It may already be active or unavailable."
            ),
        }, 409

    launch_navproxy(
        flight_execution_id,
        flight["flight_id"],
        navproxy_fc_mode=navproxy_fc_mode,
    )

    return {
        "status": "accepted",
        "message": "Flight launched.",
        "flight_execution_id": str(flight_execution_id),
        "flight_id": str(flight["flight_id"]),
    }, 200


def release_scheduled_flight_execution_service(
    flight_execution_id,
):
    """
    Return a preflight-failed scheduled Flight Execution to active status.
    """

    flight_execution = select_flight_execution(
        flight_execution_id
    )

    if flight_execution is None:
        return {
            "status": "error",
            "message": "Flight Execution was not found.",
        }, 404

    if flight_execution["root_flight_execution_id"] is None:
        released_execution = release_scheduled_flight_execution(
            flight_execution_id
        )
    else:
        released_execution = release_child_flight_execution(
            flight_execution_id
        )

    if released_execution is None:
        return {
            "status": "error",
            "message": (
                "Flight Execution could not be released because it is "
                "not a dispatched, unterminated scheduled execution."
            ),
        }, 409

    return {
        "status": "success",
        "flight_execution": released_execution,
    }, 200


def cancel_flight_execution_service(
    flight_execution_id,
):
    """
    Cancels a Flight Execution Record.
    """

    cancelled_execution = cancel_flight_execution(
        flight_execution_id
    )

    if cancelled_execution is None:
        return {
            "status": "error",
            "message": (
                "Flight Execution could not be cancelled because it is "
                "not an active execution."
            ),
        }, 409

    return {
        "status": "success",
        "flight_execution": cancelled_execution,
    }, 200


def launch_reusable_flight_execution(
    flight_execution_id,
    aviator_id,
    aircraft_id,
):
    flight = claim_reusable_flight_execution(
        flight_execution_id,
        aviator_id,
        aircraft_id,
    )

    if flight is None:
        return {
            "status": "rejected",
            "message": (
                "Flight Execution could not be launched. "
                "It may already be active or unavailable."
            ),
        }, 409

    launch_navproxy(
        flight_execution_id,
        flight["flight_id"],
        execution_mode="reusable",
    )

    return {
        "status": "accepted",
        "message": "Flight launched.",
        "flight_execution_id": str(flight_execution_id),
        "flight_id": str(flight["flight_id"]),
    }, 200


def get_flight_by_id(flight_id):
    """Retrieve a Flight record by its Flight ID."""

    return select_flight(flight_id)


def get_flight_execution(flight_execution_id):

    flight_execution = select_flight_execution(
        flight_execution_id
    )

    if flight_execution is None:
        return {
            "error": "Flight Execution Record not found."
        }, 404

    subscriptions = select_flight_plan_subscriptions(
        flight_execution["flight_plan_id"]
    )

    response = format_flight_execution(
        flight_execution
    )

    response["subscriber_names"] = [
        subscription["subscriber_name"]
        for subscription in subscriptions
    ]

    return response, 200


def get_next_flight_execution(
    root_flight_execution_id,
    current_flight_execution_id,
):
    next_flight_execution = select_next_flight_execution(
        root_flight_execution_id,
        current_flight_execution_id,
    )

    if next_flight_execution is None:
        return None, 200

    return {
        "flight_execution_id": str(
            next_flight_execution["flight_execution_id"]
        ),
        "aviator_id": str(
            next_flight_execution["aviator_id"]
        ),
        "aircraft_id": str(
            next_flight_execution["aircraft_id"]
        ),
        "via_status": next_flight_execution["via_status"]
    }, 200


def resume_via_flight_execution_service(
    flight_execution_id,
):
    flight_execution = select_flight_execution(
        flight_execution_id
    )

    if flight_execution is None:
        return {
            "error": "Flight Execution Record was not found."
        }, 404

    resume_datetime = datetime.now(timezone.utc)

    active_flight_bands = (
        select_active_flight_band_records_by_class(
            flight_execution["flight_class"]
        )
    )

    matching_flight_band = get_matching_flight_band(
        resume_datetime,
        flight_execution["operational_timezone"],
        active_flight_bands,
    )

    if matching_flight_band is None:
        return {
            "error": (
                "No active Flight Band is available "
                "for VIA resume."
            )
        }, 409

    planned_route_occupancy = build_planned_route_occupancy(
        route_ids=flight_execution["route_ids"],
        flight_band_id=matching_flight_band[
            "flight_band_id"
        ],
        commanded_cruise_speed_ft_s=matching_flight_band[
            "commanded_cruise_speed_ft_s"
        ],
        aircraft_id=flight_execution["aircraft_id"],
        requested_departure_datetime=resume_datetime,
    )

    resumed_execution = resume_via_flight_execution(
        flight_execution_id,
        resume_datetime,
        planned_route_occupancy,
    )

    if resumed_execution is None:
        return {
            "error": (
                "Flight Execution Record is not eligible "
                "for VIA resume."
            )
        }, 409

    return {
        "status": "accepted",
        "flight_execution_id": str(
            resumed_execution["flight_execution_id"]
        ),
        "via_status": resumed_execution["via_status"],
    }, 200


def get_resumable_flight_execution_by_flight_plan(
    flight_plan_id,
):
    flight_execution_id = (
        select_resumable_flight_execution_by_flight_plan(
            flight_plan_id
        )
    )

    if flight_execution_id is None:
        return None, 200

    return {
        "flight_execution_id": str(flight_execution_id),
    }, 200


def get_root_flight_execution_id(
    flight_execution_id,
):
    root_flight_execution_id = (
        select_root_flight_execution_id(
            flight_execution_id
        )
    )

    if root_flight_execution_id is None:
        return {
            "error": "Flight Execution Record was not found."
        }, 404

    return {
        "root_flight_execution_id": str(
            root_flight_execution_id
        ),
    }, 200


def list_flight_executions(
    requested_departure_datetime,
):
    if requested_departure_datetime not in (
        None,
        "null",
        "not_null",
    ):
        return {
            "error": (
                "requested_departure_datetime must be "
                "'null', 'not_null', or omitted."
            )
        }, 400

    flight_executions = select_flight_executions(
        requested_departure_datetime=requested_departure_datetime
    )

    flight_executions = normalize_flight_executions(
        flight_executions
    )

    return flight_executions, 200


def normalize_flight_executions(rows):
    return [
        format_flight_execution(row)
        for row in rows
    ]


def format_flight_execution(row):
    return {
        "flight_execution_id": str(
            row["flight_execution_id"]
        ),
        "authority_id": str(
            row["authority_id"]
        ),
        "aviator_id": str(
            row["aviator_id"]
        ),
        "aircraft_id": str(
            row["aircraft_id"]
        ),
        "aircraft_type": row.get("aircraft_type"),
        "flight_calibration": row["flight_calibration"],
        "flight_class": row["flight_class"],
        "origin_site_id": str(
            row["origin_site_id"]
        ),
        "destination_site_id": str(
            row["destination_site_id"]
        ),
        "destination_type": row["destination_type"],
        "drop_address_id": (
            str(row["drop_address_id"])
            if row["drop_address_id"] is not None
            else None
        ),
        "departure_droneport_id": (
            str(row["departure_droneport_id"])
            if row["departure_droneport_id"]
            else None
        ),
        "arrival_droneport_id": (
            str(row["arrival_droneport_id"])
            if row["arrival_droneport_id"]
            else None
        ),
        "route_ids": [
          str(route_id)
          for route_id in row["route_ids"]
        ],
        "requested_departure_datetime": (
            row["requested_departure_datetime"].isoformat()
            if row["requested_departure_datetime"]
            else None
        ),
        "operational_timezone": row[
            "operational_timezone"
        ],
        "via_status": row["via_status"],
    }


def advance_flight_execution_route_segment(
    flight_execution_id,
    segment_index,
):
    """Persist NAVProxy's authoritative geographic segment progression."""

    updated_execution = update_flight_execution_route_segment_index(
        flight_execution_id,
        segment_index,
    )

    if updated_execution is None:
        raise RuntimeError(
            "Flight Execution segment progression update failed: "
            f"execution={flight_execution_id} "
            f"segment_index={segment_index}"
        )

    return updated_execution


