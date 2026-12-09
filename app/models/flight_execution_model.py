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
Flight Execution API object model implementation source file.

Author:
DroneNav Project Contributors

Created: 2026-07-15

Notes:
This software is intended to support drone navigation,
route planning, corridor management, and airspace safety
operations. All operational use remains the responsibility
of the aircraft operator and applicable regulatory authorities.

DroneNav - Flight Execution persistence model.

A Flight Execution Record is the single concise, machine-readable
translation of one immutable Drupal Flight Plan. NAVProxy is its
exclusive consumer.
"""

import json

from sqlalchemy import bindparam, text

from app.config.database import engine

from app.models.route_occupancy_state_model import (
    insert_route_occupancy_state,
)

from app.config.constants import (
    EXECUTION_STATUS_ACTIVE,
    EXECUTION_STATUS_COMPLETED,
    EXECUTION_STATUS_DISPATCHED,
    EXECUTION_STATUS_EXPIRED,
    EXECUTION_STATUS_REVOKED,
    EXECUTION_STATUS_SUSPENDED,
    EXECUTION_STATUS_CANCELLED,
    EXECUTION_STATUS_HOLDING,
)

EXECUTION_STATUSES = {
    EXECUTION_STATUS_ACTIVE,
    EXECUTION_STATUS_COMPLETED,
    EXECUTION_STATUS_DISPATCHED,
    EXECUTION_STATUS_EXPIRED,
    EXECUTION_STATUS_SUSPENDED,
    EXECUTION_STATUS_REVOKED,
    EXECUTION_STATUS_CANCELLED,
    EXECUTION_STATUS_HOLDING,
}


def insert_flight_execution_record(connection, data, planned_route_occupancy=None):

    route_ids = _normalize_route_ids(data.get("route_ids", []))

    planned_route_occupancy = (
        planned_route_occupancy or []
    )

    execution_status = data.get(
        "execution_status",
        EXECUTION_STATUS_ACTIVE,
    )

    _validate_execution_status(execution_status)

    result = connection.execute(
        text("""
            INSERT INTO flight_executions (
                flight_plan_id,
                root_flight_execution_id,
                via_status,
                authority_id,
                aviator_id,
                aircraft_id,
                flight_calibration,
                flight_class,
                origin_site_id,
                destination_site_id,
                destination_type,
                drop_address_id,
                departure_droneport_id,
                arrival_droneport_id,
                requested_departure_datetime,
                flight_termination_datetime,
                operational_timezone,
                execution_status
            )
            VALUES (
                :flight_plan_id,
                :root_flight_execution_id,
                :via_status,
                :authority_id,
                :aviator_id,
                :aircraft_id,
                :flight_calibration,
                :flight_class,
                :origin_site_id,
                :destination_site_id,
                :destination_type,
                :drop_address_id,
                :departure_droneport_id,
                :arrival_droneport_id,
                :requested_departure_datetime,
                :flight_termination_datetime,
                :operational_timezone,
                :execution_status
            )
            RETURNING
                flight_execution_id,
                flight_plan_id,
                root_flight_execution_id,
                authority_id,
                aviator_id,
                aircraft_id,
                flight_calibration,
                flight_class,
                origin_site_id,
                destination_site_id,
                destination_type,
                drop_address_id,
                departure_droneport_id,
                arrival_droneport_id,
                requested_departure_datetime,
                flight_termination_datetime,
                operational_timezone,
                execution_status,
                created_at,
                updated_at
        """),
        {
            "flight_plan_id": data["flight_plan_id"],
            "root_flight_execution_id": data.get("root_flight_execution_id"),
            "via_status": None,
            "authority_id": data["authority_id"],
            "aviator_id": data["aviator_id"],
            "aircraft_id": data["aircraft_id"],
            "flight_calibration": data.get("flight_calibration", False),
            "flight_class": data["flight_class"],
            "origin_site_id": data["origin_site_id"],
            "destination_site_id": data["destination_site_id"],
            "destination_type": data["destination_type"],
            "drop_address_id": data["drop_address_id"],
            "departure_droneport_id":
                data.get("departure_droneport_id"),
            "arrival_droneport_id":
                data.get("arrival_droneport_id"),
            "requested_departure_datetime":
                data.get("requested_departure_datetime"),
            "flight_termination_datetime":
                data.get("flight_termination_datetime"),
            "operational_timezone":
                data["operational_timezone"],
            "execution_status": execution_status,
        },
    )

    record = dict(result.mappings().one())

    aircraft_result = connection.execute(
        text("""
            SELECT aircraft_type
            FROM aircraft
            WHERE aircraft_id = :aircraft_id
        """),
        {"aircraft_id": record["aircraft_id"]},
    )

    record["aircraft_type"] = aircraft_result.scalar_one()

    _insert_flight_execution_routes(
        connection,
        record["flight_execution_id"],
        route_ids,
    )

    for occupancy in planned_route_occupancy:
        insert_route_occupancy_state(
            connection,
            route_id=occupancy["route_id"],
            sequence_number=occupancy["sequence_number"],
            flight_band_id=occupancy["flight_band_id"],
            flight_execution_id=record[
                "flight_execution_id"
            ],
            aircraft_id=occupancy["aircraft_id"],
            planned_entry_time=occupancy[
                "planned_entry_time"
            ],
            planned_exit_time=occupancy[
                "planned_exit_time"
            ],
        )

    record["route_ids"] = route_ids

    return record


def select_flight(flight_id):
    """Retrieve a Flight record by its Flight ID."""

    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    flight_id,
                    flight_execution_id,
                    aviator_id,
                    aircraft_id,
                    scheduled_departure_utc,
                    created_at
                FROM flight
                WHERE flight_id = :flight_id
            """),
            {"flight_id": flight_id},
        )

        row = result.mappings().first()

        if row is None:
            return None

        return dict(row)


def select_flight_execution(flight_execution_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    flight_execution_id,
                    flight_plan_id,
                    root_flight_execution_id,
                    via_status,
                    authority_id,
                    fe.aviator_id,
                    fe.aircraft_id,
                    aircraft_type,
                    flight_calibration,
                    flight_class,
                    origin_site_id,
                    destination_site_id,
                    fe.destination_type,
                    fe.drop_address_id,
                    departure_droneport_id,
                    arrival_droneport_id,
                    requested_departure_datetime,
                    flight_termination_datetime,
                    operational_timezone,
                    execution_status,
                    fe.created_at,
                    fe.updated_at
                FROM flight_executions fe
                JOIN aircraft a
                  ON a.aircraft_id = fe.aircraft_id
               WHERE fe.flight_execution_id = :flight_execution_id
            """),
            {"flight_execution_id": flight_execution_id},
        )

        row = result.mappings().first()
        if row is None:
            return None

        record = dict(row)
        record["route_ids"] = _select_flight_execution_routes(
            connection,
            flight_execution_id,
        )
        return record


def select_flight_execution_by_flight_plan(flight_plan_id, root=True):
    root_filter = ""

    if root:
        root_filter = (
            "AND root_flight_execution_id IS NULL"
        )

    with engine.connect() as connection:
        result = connection.execute(
            text(f"""
                SELECT
                    flight_execution_id,
                    flight_plan_id,
                    root_flight_execution_id,
                    via_status,
                    authority_id,
                    fe.aviator_id,
                    fe.aircraft_id,
                    aircraft_type,
                    flight_calibration,
                    flight_class,
                    origin_site_id,
                    destination_site_id,
                    fe.destination_type,
                    fe.drop_address_id,
                    departure_droneport_id,
                    arrival_droneport_id,
                    requested_departure_datetime,
                    flight_termination_datetime,
                    operational_timezone,
                    execution_status,
                    fe.created_at,
                    fe.updated_at
                FROM flight_executions fe
                JOIN aircraft a
                  ON a.aircraft_id = fe.aircraft_id
               WHERE fe.flight_plan_id = :flight_plan_id
                {root_filter}
               ORDER BY fe.flight_execution_id
            """),
            {"flight_plan_id": flight_plan_id},
        )

        if not root:
            records = []

            for row in result.mappings().all():
                record = dict(row)
                record["route_ids"] = (
                    _select_flight_execution_routes(
                        connection,
                        record["flight_execution_id"],
                    )
                )
                records.append(record)

            return records

        row = result.mappings().first()
        if row is None:
            return None

        record = dict(row)
        record["route_ids"] = _select_flight_execution_routes(
            connection,
            record["flight_execution_id"],
        )
        return record


def select_flight_executions(
    authority_id=None,
    execution_status=None,
    requested_departure_datetime=None,
):
    if execution_status is not None:
        _validate_execution_status(execution_status)

    if requested_departure_datetime not in (None, "null", "not_null"):
        raise ValueError(
            "requested_departure_datetime must be null or not_null"
        )

    departure_filter = ""
    if requested_departure_datetime == "null":
        departure_filter = (
            "AND requested_departure_datetime IS NULL"
        )
    elif requested_departure_datetime == "not_null":
        departure_filter = (
            "AND requested_departure_datetime IS NOT NULL "
            "AND requested_departure_datetime >= NOW()"
        )

    query = text(f"""
        SELECT
            flight_execution_id,
            flight_plan_id,
            authority_id,
            fe.aviator_id,
            fe.aircraft_id,
            aircraft_type,
            flight_calibration,
            flight_class,
            origin_site_id,
            destination_site_id,
            fe.destination_type,
            fe.drop_address_id,
            departure_droneport_id,
            arrival_droneport_id,
            requested_departure_datetime,
            flight_termination_datetime,
            operational_timezone,
            execution_status,
            via_status,
            fe.created_at,
            fe.updated_at
        FROM flight_executions fe
        JOIN aircraft a
          ON a.aircraft_id = fe.aircraft_id
       WHERE (
            :authority_id IS NULL
            OR fe.authority_id = :authority_id
        )
          AND (
            :execution_status IS NULL
            OR fe.execution_status = :execution_status
          )
          {departure_filter}
        ORDER BY
            fe.requested_departure_datetime NULLS FIRST,
            fe.created_at DESC
    """)

    with engine.connect() as connection:
        result = connection.execute(
            query,
            {
                "authority_id": authority_id,
                "execution_status": execution_status,
            },
        )

        records = [dict(row) for row in result.mappings().all()]
        route_map = _select_routes_for_flight_executions(
            connection,
            [record["flight_execution_id"] for record in records],
        )

        for record in records:
            record["route_ids"] = route_map.get(
                record["flight_execution_id"],
                [],
            )

        return records


def update_flight_execution_status(
    flight_execution_id,
    execution_status,
):
    _validate_execution_status(execution_status)

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :execution_status,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                RETURNING
                    flight_execution_id,
                    execution_status,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "execution_status": execution_status,
            },
        )

        row = result.mappings().first()
        return dict(row) if row is not None else None


def update_flight_execution_route_segment_index(
    flight_execution_id,
    segment_index,
):
    """Persist geographic Route segment progression."""

    if (
        isinstance(segment_index, bool)
        or not isinstance(segment_index, int)
        or segment_index < 0
    ):
        raise ValueError(
            "segment_index must be a nonnegative integer."
        )

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    active_route_segment_index = :segment_index
                WHERE flight_execution_id = :flight_execution_id
                  AND active_route_segment_index <= :segment_index
                RETURNING
                    flight_execution_id,
                    active_route_segment_index
            """),
            {
                "flight_execution_id": flight_execution_id,
                "segment_index": segment_index,
            },
        )

        row = result.mappings().first()
        return dict(row) if row is not None else None


def select_flight_execution_route_segment_index(
    flight_execution_id,
):
    """Read the current geographic Route segment index."""

    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT active_route_segment_index
                FROM flight_executions
                WHERE flight_execution_id = :flight_execution_id
            """),
            {
                "flight_execution_id": flight_execution_id,
            },
        )

        row = result.mappings().first()

        if row is None:
            return None

        return row["active_route_segment_index"]


def update_requested_departure_datetime(
    flight_execution_id,
    requested_departure_datetime,
):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    requested_departure_datetime =
                        :requested_departure_datetime,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                  AND requested_departure_datetime IS NULL
                RETURNING
                    flight_execution_id,
                    requested_departure_datetime,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "requested_departure_datetime":
                    requested_departure_datetime,
            },
        )

        row = result.mappings().first()
        return dict(row) if row is not None else None


def update_flight_termination_datetime(
    flight_execution_id,
    flight_termination_datetime,
):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    flight_termination_datetime =
                        :flight_termination_datetime,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                RETURNING
                    flight_execution_id,
                    flight_termination_datetime,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "flight_termination_datetime":
                    flight_termination_datetime,
            },
        )

        row = result.mappings().first()
        return dict(row) if row is not None else None


def complete_scheduled_flight_execution(
    flight_execution_id,
    flight_termination_datetime,
):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    flight_termination_datetime =
                        :flight_termination_datetime,
                    execution_status = :completed_status,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                  AND requested_departure_datetime IS NOT NULL
                  AND execution_status = :dispatched_status
                RETURNING
                    flight_execution_id,
                    execution_status,
                    flight_termination_datetime,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "flight_termination_datetime":
                    flight_termination_datetime,
                "completed_status": EXECUTION_STATUS_COMPLETED,
                "dispatched_status": EXECUTION_STATUS_DISPATCHED,
            },
        )

        row = result.mappings().first()
        return dict(row) if row is not None else None


def select_next_flight_execution(
    root_flight_execution_id,
    current_flight_execution_id,
):
    """
    Return the next holding Flight Execution in a root FER series.
    """

    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    flight_execution_id,
                    aviator_id,
                    aircraft_id,
                    via_status
                FROM flight_executions
                WHERE root_flight_execution_id =
                    :root_flight_execution_id
                  AND flight_execution_id >
                    :current_flight_execution_id
                  AND execution_status = :holding_status
                  AND flight_termination_datetime IS NULL
                ORDER BY flight_execution_id
                LIMIT 1
            """),
            {
                "root_flight_execution_id":
                    root_flight_execution_id,
                "current_flight_execution_id":
                    current_flight_execution_id,
                "holding_status":
                    EXECUTION_STATUS_HOLDING,
            },
        )

        row = result.mappings().first()

        return dict(row) if row is not None else None


def resume_via_flight_execution(
    flight_execution_id,
    resume_datetime,
    planned_route_occupancy,
):
    """
    Authorize a child Flight Execution to resume after a VIA stop.
    """
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    via_status = 'resumed',
                    updated_at = NOW(),
                    requested_departure_datetime =
                        :resume_datetime
                WHERE flight_execution_id = :flight_execution_id
                  AND root_flight_execution_id IS NOT NULL
                  AND execution_status = :holding_status
                  AND via_status IS NULL
                  AND flight_termination_datetime IS NULL
                RETURNING
                    flight_execution_id,
                    via_status,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "resume_datetime": resume_datetime,
                "holding_status": EXECUTION_STATUS_HOLDING,
            },
        )

        row = result.mappings().first()

        if row is None:
            return None

        for occupancy in planned_route_occupancy:
            insert_route_occupancy_state(
                connection,
                route_id=occupancy["route_id"],
                sequence_number=occupancy["sequence_number"],
                flight_band_id=occupancy["flight_band_id"],
                flight_execution_id=flight_execution_id,
                aircraft_id=occupancy["aircraft_id"],
                planned_entry_time=occupancy[
                    "planned_entry_time"
                ],
                planned_exit_time=occupancy[
                    "planned_exit_time"
                ],
            )

        return dict(row)


def select_resumable_flight_execution_by_flight_plan(
    flight_plan_id,
):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT flight_execution_id
                FROM flight_executions
                WHERE flight_plan_id = :flight_plan_id
                  AND root_flight_execution_id IS NOT NULL
                  AND via_status IS NULL
                ORDER BY flight_execution_id
                LIMIT 1
            """),
            {"flight_plan_id": flight_plan_id},
        )

        row = result.mappings().first()

        return (
            row["flight_execution_id"]
            if row is not None
            else None
        )


def select_flight_plan_notification_context(flight_execution_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    flight_plan_id,
                    COALESCE(
                        root_flight_execution_id,
                        flight_execution_id
                    ) AS root_flight_execution_id
                FROM flight_executions
                WHERE flight_execution_id = :flight_execution_id
            """),
            {
                "flight_execution_id": flight_execution_id,
            },
        )

        row = result.mappings().first()

        return dict(row) if row is not None else None


def select_root_flight_execution_id(
    flight_execution_id,
):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT COALESCE(
                    root_flight_execution_id,
                    flight_execution_id
                ) AS root_flight_execution_id
                FROM flight_executions
                WHERE flight_execution_id = :flight_execution_id
            """),
            {
                "flight_execution_id": flight_execution_id,
            },
        )

        row = result.mappings().first()

        return (
            row["root_flight_execution_id"]
            if row is not None
            else None
        )


def select_flight_executions_ready_for_dispatch(
    preflight_window_minutes,
    expiration_grace_minutes,
):
    preflight_window_minutes = int(preflight_window_minutes)
    expiration_grace_minutes = int(expiration_grace_minutes)

    if preflight_window_minutes < 0:
        raise ValueError(
            "preflight_window_minutes must not be negative"
        )

    if expiration_grace_minutes < 0:
        raise ValueError(
            "expiration_grace_minutes must not be negative"
        )

    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    flight_execution_id,
                    flight_plan_id,
                    aviator_id,
                    aircraft_id,
                    requested_departure_datetime
                FROM flight_executions
                WHERE requested_departure_datetime IS NOT NULL
                  AND flight_termination_datetime IS NULL
                  AND execution_status = :active_status
                  AND root_flight_execution_id IS NULL
                  AND requested_departure_datetime
                      <= NOW()
                         + (
                             :preflight_window_minutes
                             * INTERVAL '1 minute'
                         )
                  AND requested_departure_datetime
                      > NOW()
                        - (
                            :expiration_grace_minutes
                            * INTERVAL '1 minute'
                        )
                ORDER BY
                    requested_departure_datetime,
                    flight_execution_id
            """),
            {
                "active_status": EXECUTION_STATUS_ACTIVE,
                "preflight_window_minutes":
                    preflight_window_minutes,
                "expiration_grace_minutes":
                    expiration_grace_minutes,
            },
        )

        return [
            dict(row)
            for row in result.mappings().all()
        ]


def _create_flight(
    connection,
    flight_execution_id,
    aviator_id,
    aircraft_id,
    scheduled_departure_utc,
):
    """
    Create and return the Flight anchor for a claimed Flight Execution.

    The caller must already hold the Flight Execution row lock.
    """

    result = connection.execute(
        text("""
            INSERT INTO flight (
                flight_execution_id,
                aviator_id,
                aircraft_id,
                scheduled_departure_utc
            )
            VALUES (
                :flight_execution_id,
                :aviator_id,
                :aircraft_id,
                :scheduled_departure_utc
            )
            RETURNING
                flight_id,
                flight_execution_id,
                aviator_id,
                aircraft_id,
                scheduled_departure_utc,
                created_at
        """),
        {
            "flight_execution_id": flight_execution_id,
            "aviator_id": aviator_id,
            "aircraft_id": aircraft_id,
            "scheduled_departure_utc": scheduled_departure_utc,
        },
    )

    return dict(result.mappings().one())


def _create_initial_flight_log(
    connection,
    flight,
):
    """
    Append the initial Flight Log entry before NAVProxy is launched.
    """

    result = connection.execute(
        text("""
            INSERT INTO flight_log (
                flight_id,
                flight_execution_id,
                lifecycle_phase,
                event_type,
                event_status,
                message,
                details
            )
            VALUES (
                :flight_id,
                :flight_execution_id,
                'pre_flight',
                'flight_created',
                'started',
                'Flight created and prepared for NAVProxy execution.',
                NULL
            )
            RETURNING flight_log_id
        """),
        {
            "flight_id": flight["flight_id"],
            "flight_execution_id": flight["flight_execution_id"],
        },
    )

    return str(result.scalar_one())


def dispatch_child_flight_execution(
    flight_execution_id,
    aviator_id,
    aircraft_id,
):
    """
    Dispatch a child Flight Execution within an owned FER series.
    """

    with engine.begin() as connection:
        execution_result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :dispatched_status,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                  AND root_flight_execution_id IS NOT NULL
                  AND execution_status = :holding_status
                  AND flight_termination_datetime IS NULL
                RETURNING
                    flight_execution_id
            """),
            {
                "flight_execution_id": flight_execution_id,
                "holding_status": EXECUTION_STATUS_HOLDING,
                "dispatched_status": EXECUTION_STATUS_DISPATCHED,
            },
        )

        execution = execution_result.mappings().first()

        if execution is None:
            return None

        flight = _create_flight(
            connection=connection,
            flight_execution_id=execution["flight_execution_id"],
            aviator_id=aviator_id,
            aircraft_id=aircraft_id,
            scheduled_departure_utc=None,
        )

        flight["initial_flight_log_id"] = _create_initial_flight_log(
            connection=connection,
            flight=flight,
        )

        return flight


def claim_scheduled_flight_execution(
    flight_execution_id,
    aviator_id,
    aircraft_id,
):
    """
    Atomically claim a scheduled Flight Execution.


    A scheduled Flight Execution may be dispatched only once.
    Returns the created Flight, or None when the execution is
    no longer eligible.
    """

    with engine.begin() as connection:

        execution_result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :dispatched_status,
                    updated_at = NOW()
                WHERE flight_execution_id =
                    :flight_execution_id
                  AND execution_status =
                    :active_status
                  AND requested_departure_datetime
                    IS NOT NULL
                  AND flight_termination_datetime
                    IS NULL
                RETURNING
                    flight_execution_id,
                    requested_departure_datetime
                        AS scheduled_departure_utc
            """),
            {
                "flight_execution_id":
                    flight_execution_id,
                "active_status":
                    EXECUTION_STATUS_ACTIVE,
                "dispatched_status":
                    EXECUTION_STATUS_DISPATCHED,
            },
        )

        execution = execution_result.mappings().first()

        if execution is None:
            return None

        flight = _create_flight(
            connection=connection,
            flight_execution_id=execution["flight_execution_id"],
            aviator_id=aviator_id,
            aircraft_id=aircraft_id,
            scheduled_departure_utc=execution["scheduled_departure_utc"],
        )

        flight["initial_flight_log_id"] = _create_initial_flight_log(
            connection=connection,
            flight=flight,
        )

        return flight


def release_scheduled_flight_execution(
    flight_execution_id,
):
    """
    Return a preflight-failed scheduled Flight Execution to active status.

    Only a dispatched, unterminated scheduled execution may be released.
    """

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :active_status,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                  AND requested_departure_datetime IS NOT NULL
                  AND flight_termination_datetime IS NULL
                  AND execution_status = :dispatched_status
                RETURNING
                    flight_execution_id,
                    execution_status,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "active_status": EXECUTION_STATUS_ACTIVE,
                "dispatched_status": EXECUTION_STATUS_DISPATCHED,
            },
        )

        row = result.mappings().first()

        return dict(row) if row is not None else None


def release_child_flight_execution(
    flight_execution_id,
):
    """
    Return a preflight-failed child Flight Execution to holding status.
    """

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :holding_status,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                  AND root_flight_execution_id IS NOT NULL
                  AND flight_termination_datetime IS NULL
                  AND execution_status = :dispatched_status
                RETURNING
                    flight_execution_id,
                    execution_status,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "holding_status": EXECUTION_STATUS_HOLDING,
                "dispatched_status": EXECUTION_STATUS_DISPATCHED,
            },
        )

        row = result.mappings().first()

        return dict(row) if row is not None else None


def cancel_flight_execution(
    flight_execution_id,
):
    """
    Cancel a Flight Execution Record.

    Only an active record can be cancelled.
    """

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :cancelled_status,
                    updated_at = NOW()
                WHERE flight_execution_id = :flight_execution_id
                  AND flight_termination_datetime IS NULL
                  AND execution_status = :active_status
                RETURNING
                    flight_execution_id,
                    execution_status,
                    updated_at
            """),
            {
                "flight_execution_id": flight_execution_id,
                "cancelled_status": EXECUTION_STATUS_CANCELLED,
                "active_status": EXECUTION_STATUS_ACTIVE,
            },
        )

        row = result.mappings().first()

        return dict(row) if row is not None else None


def claim_reusable_flight_execution(
    flight_execution_id,
    aviator_id,
    aircraft_id,
):
    """
    Atomically claim a reusable Flight Execution.

    A reusable Flight Execution may create multiple Flights.
    Returns the created Flight, or None when the execution is
    no longer eligible.
    """

    with engine.begin() as connection:

        execution_result = connection.execute(
            text("""
                SELECT
                    flight_execution_id,
                    NOW() AS scheduled_departure_utc
                FROM flight_executions
                WHERE flight_execution_id =
                    :flight_execution_id
                  AND execution_status =
                    :execution_status
                  AND requested_departure_datetime
                    IS NULL
                  AND flight_termination_datetime
                    IS NULL
                FOR UPDATE SKIP LOCKED
            """),
            {
                "flight_execution_id":
                    flight_execution_id,
                "execution_status":
                    EXECUTION_STATUS_ACTIVE,
            },
        )

        execution = execution_result.mappings().first()

        if execution is None:
            return None

        flight = _create_flight(
            connection=connection,
            flight_execution_id=execution["flight_execution_id"],
            aviator_id=aviator_id,
            aircraft_id=aircraft_id,
            scheduled_departure_utc=execution["scheduled_departure_utc"],
        )

        flight["initial_flight_log_id"] = _create_initial_flight_log(
            connection=connection,
            flight=flight,
        )

        return flight


def expire_scheduled_flight_executions(late_launch_minutes):
    late_launch_minutes = int(late_launch_minutes)
    if late_launch_minutes < 0:
        raise ValueError(
            "late_launch_minutes must not be negative"
        )

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE flight_executions
                SET
                    execution_status = :expired_status,
                    updated_at = NOW()
                WHERE requested_departure_datetime IS NOT NULL
                  AND flight_termination_datetime IS NULL
                  AND execution_status IN (
                      :active_status,
                      :suspended_status
                  )
                  AND requested_departure_datetime
                      + (
                          :late_launch_minutes
                          * INTERVAL '1 minute'
                      ) <= NOW()
                RETURNING flight_execution_id
            """),
            {
                "expired_status": EXECUTION_STATUS_EXPIRED,
                "active_status": EXECUTION_STATUS_ACTIVE,
                "suspended_status":
                    EXECUTION_STATUS_SUSPENDED,
                "late_launch_minutes": late_launch_minutes,
            },
        )

        return [
            row["flight_execution_id"]
            for row in result.mappings().all()
        ]


def delete_flight_execution(flight_execution_id):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                DELETE FROM flight_executions
                WHERE flight_execution_id = :flight_execution_id
                RETURNING flight_execution_id
            """),
            {"flight_execution_id": flight_execution_id},
        )

        return result.scalar_one_or_none() is not None


def _insert_flight_execution_routes(
    connection,
    flight_execution_id,
    route_ids,
):
    for sequence_number, route_id in enumerate(
        route_ids,
        start=1,
    ):
        connection.execute(
            text("""
                INSERT INTO flight_execution_routes (
                    flight_execution_id,
                    sequence_number,
                    route_id
                )
                VALUES (
                    :flight_execution_id,
                    :sequence_number,
                    :route_id
                )
            """),
            {
                "flight_execution_id": flight_execution_id,
                "sequence_number": sequence_number,
                "route_id": route_id,
            },
        )


def _select_flight_execution_routes(
    connection,
    flight_execution_id,
):
    result = connection.execute(
        text("""
            SELECT route_id
            FROM flight_execution_routes
            WHERE flight_execution_id = :flight_execution_id
            ORDER BY sequence_number
        """),
        {"flight_execution_id": flight_execution_id},
    )

    return [
        row["route_id"]
        for row in result.mappings().all()
    ]


def update_flight_execution_route_mission_ranges(
    flight_execution_id,
    route_ranges,
):
    with engine.begin() as connection:
        for route_range in route_ranges:
            result = connection.execute(
                text("""
                    UPDATE flight_execution_routes
                    SET
                        start_mission_sequence =
                            :start_mission_sequence,
                        end_mission_sequence =
                            :end_mission_sequence,
                        segment_mission_sequences =
                            :segment_mission_sequences,
                        managed_intersections =
                            CAST(:managed_intersections AS JSONB)
                    WHERE flight_execution_id = :flight_execution_id
                      AND sequence_number = :sequence_number
                """),
                {
                    "flight_execution_id": flight_execution_id,
                    "sequence_number": (
                        route_range["route_index"] + 1
                    ),
                    "start_mission_sequence": (
                        route_range["start_mission_sequence"]
                    ),
                    "end_mission_sequence": (
                        route_range["end_mission_sequence"]
                    ),
                    "segment_mission_sequences": (
                        route_range["segment_mission_sequences"]
                    ),
                    "managed_intersections": json.dumps(
                        route_range["managed_intersections"]
                    ),
                },
            )

            if result.rowcount != 1:
                raise RuntimeError(
                    "Could not persist mission range for "
                    f"Route occurrence {route_range['route_index'] + 1} "
                    f"in Flight Execution {flight_execution_id}."
                )


def select_flight_execution_route_ranges(
    flight_execution_id,
):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                WITH RECURSIVE route_path AS (
                    SELECT
                        fer.flight_execution_id,
                        fer.sequence_number,
                        fer.route_id,
                        fer.start_mission_sequence,
                        fer.end_mission_sequence,
                        fer.segment_mission_sequences,
                        fer.managed_intersections,
                        r.origin_route_node_id,
                        r.destination_route_node_id,
                        r.direction,
                        d.route_node_id AS entry_node_id,
                        CASE
                            WHEN r.direction = 0
                                THEN r.destination_route_node_id
                            WHEN r.direction = 1
                                THEN r.origin_route_node_id
                            WHEN d.route_node_id = r.origin_route_node_id
                                THEN r.destination_route_node_id
                            ELSE r.origin_route_node_id
                        END AS exit_node_id
                    FROM flight_execution_routes fer
                    JOIN flight_executions fe
                        ON fe.flight_execution_id = fer.flight_execution_id
                    JOIN droneports d
                        ON d.droneport_id = fe.departure_droneport_id
                    JOIN routes r
                        ON r.route_id = fer.route_id
                    WHERE fer.flight_execution_id = :flight_execution_id
                      AND fer.sequence_number = (
                          SELECT MIN(sequence_number)
                          FROM flight_execution_routes
                          WHERE flight_execution_id = :flight_execution_id
                      )

                    UNION ALL

                    SELECT
                        fer.flight_execution_id,
                        fer.sequence_number,
                        fer.route_id,
                        fer.start_mission_sequence,
                        fer.end_mission_sequence,
                        fer.segment_mission_sequences,
                        fer.managed_intersections,
                        r.origin_route_node_id,
                        r.destination_route_node_id,
                        r.direction,
                        previous.exit_node_id,
                        CASE
                            WHEN r.direction = 0
                                THEN r.destination_route_node_id
                            WHEN r.direction = 1
                                THEN r.origin_route_node_id
                            WHEN previous.exit_node_id = r.origin_route_node_id
                                THEN r.destination_route_node_id
                            ELSE r.origin_route_node_id
                        END
                    FROM route_path previous
                    JOIN flight_execution_routes fer
                        ON fer.flight_execution_id = previous.flight_execution_id
                       AND fer.sequence_number = (
                           SELECT MIN(sequence_number)
                           FROM flight_execution_routes
                           WHERE flight_execution_id = previous.flight_execution_id
                             AND sequence_number > previous.sequence_number
                       )
                    JOIN routes r
                        ON r.route_id = fer.route_id
                )
                SELECT
                    path.sequence_number,
                    path.route_id,
                    path.entry_node_id,
                    path.exit_node_id,
                    path.start_mission_sequence,
                    path.end_mission_sequence,
                    path.segment_mission_sequences,
                    path.managed_intersections,
                    d.route_node_id AS intersection_route_node_id,
                    d.droneport_id AS intersection_droneport_id,
                    d.droneport_diameter_ft AS intersection_diameter_ft,
                    ST_X(d.geometry) AS intersection_longitude,
                    ST_Y(d.geometry) AS intersection_latitude
                FROM route_path path
                LEFT JOIN flight_execution_routes next_fer
                    ON next_fer.flight_execution_id = path.flight_execution_id
                   AND next_fer.sequence_number = (
                       SELECT MIN(sequence_number)
                       FROM flight_execution_routes
                       WHERE flight_execution_id = path.flight_execution_id
                         AND sequence_number > path.sequence_number
                   )
                LEFT JOIN droneports d
                    ON d.route_node_id = path.exit_node_id
                   AND next_fer.route_id IS NOT NULL
                ORDER BY path.sequence_number
            """),
            {
                "flight_execution_id": flight_execution_id,
            },
        )

        return [
            dict(row)
            for row in result.mappings().all()
        ]


def _select_routes_for_flight_executions(
    connection,
    flight_execution_ids,
):
    if not flight_execution_ids:
        return {}

    result = connection.execute(
        text("""
            SELECT
                flight_execution_id,
                route_id
            FROM flight_execution_routes
            WHERE flight_execution_id IN :flight_execution_ids
            ORDER BY
                flight_execution_id,
                sequence_number
        """).bindparams(
            bindparam(
                "flight_execution_ids",
                expanding=True,
            )
        ),
        {"flight_execution_ids": flight_execution_ids},
    )

    route_map = {}
    for row in result.mappings().all():
        route_map.setdefault(
            row["flight_execution_id"],
            [],
        ).append(row["route_id"])

    return route_map


def _normalize_route_ids(route_ids):
    if route_ids is None:
        return []

    if not isinstance(route_ids, (list, tuple)):
        raise ValueError("route_ids must be an ordered list")

    return [str(route_id) for route_id in route_ids]


def _validate_execution_status(execution_status):
    if execution_status not in EXECUTION_STATUSES:
        raise ValueError(
            "Invalid Flight Execution status: "
            f"{execution_status}"
        )


