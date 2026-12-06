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
Aircraft Peripheral API object model implementation source file.

Author:
DroneNav Project Contributors

Created:
2026-12-05

Notes:
This software is intended to support drone navigation,
route planning, corridor management, and airspace safety
operations. All operational use remains the responsibility
of the aircraft operator and applicable regulatory authorities.
"""


import json

from sqlalchemy import text

from app.config.database import engine


def insert_aircraft_peripheral_record(data):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                INSERT INTO aircraft_peripherals (
                    aircraft_id,
                    peripheral_name,
                    profile_id,
                    profile_version,
                    installation_parameters,
                    safety_critical,
                    operational_status,
                    created_by
                )
                VALUES (
                    :aircraft_id,
                    :peripheral_name,
                    :profile_id,
                    :profile_version,
                    CAST(:installation_parameters AS jsonb),
                    :safety_critical,
                    :operational_status,
                    :created_by
                )
                RETURNING aircraft_peripheral_id
            """),
            {
                "aircraft_id": data["aircraft_id"],
                "peripheral_name": data["peripheral_name"],
                "profile_id": data["profile_id"],
                "profile_version": data["profile_version"],
                "installation_parameters": json.dumps(
                    data["installation_parameters"]
                ),
                "safety_critical": data.get(
                    "safety_critical", False
                ),
                "operational_status": data.get(
                    "operational_status", "inactive"
                ),
                "created_by": data["created_by"],
            }
        )

        return str(result.scalar())


def select_aircraft_peripheral_record(aircraft_peripheral_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    aircraft_peripheral_id,
                    aircraft_id,
                    peripheral_name,
                    profile_id,
                    profile_version,
                    installation_parameters,
                    safety_critical,
                    operational_status,
                    created_at,
                    created_by,
                    updated_at,
                    updated_by
                FROM aircraft_peripherals
                WHERE aircraft_peripheral_id = :aircraft_peripheral_id
            """),
            {
                "aircraft_peripheral_id": aircraft_peripheral_id
            }
        )

        return result.mappings().first()


def select_aircraft_peripheral_records(aircraft_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    aircraft_peripheral_id,
                    aircraft_id,
                    peripheral_name,
                    profile_id,
                    profile_version,
                    installation_parameters,
                    safety_critical,
                    operational_status,
                    created_at,
                    created_by,
                    updated_at,
                    updated_by
                FROM aircraft_peripherals
                WHERE aircraft_id = :aircraft_id
                ORDER BY peripheral_name, aircraft_peripheral_id
            """),
            {"aircraft_id": aircraft_id}
        )

        return result.mappings().all()


def patch_aircraft_peripheral_record(
    aircraft_peripheral_id, data
):
    allowed_fields = [
        "peripheral_name",
        "profile_id",
        "profile_version",
        "installation_parameters",
        "safety_critical",
        "operational_status",
    ]

    set_clauses = []
    params = {
        "aircraft_peripheral_id": aircraft_peripheral_id,
        "updated_by": data["updated_by"],
    }

    for field in allowed_fields:
        if field not in data:
            continue

        if field == "installation_parameters":
            set_clauses.append(
                "installation_parameters = "
                "CAST(:installation_parameters AS jsonb)"
            )
            params[field] = json.dumps(data[field])
        else:
            set_clauses.append(f"{field} = :{field}")
            params[field] = data[field]

    if not set_clauses:
        return None

    with engine.begin() as connection:
        result = connection.execute(
            text(f"""
                UPDATE aircraft_peripherals
                SET
                    {", ".join(set_clauses)},
                    updated_at = now(),
                    updated_by = :updated_by
                WHERE aircraft_peripheral_id = :aircraft_peripheral_id
                RETURNING aircraft_peripheral_id
            """),
            params
        )

        return result.mappings().first()


def delete_aircraft_peripheral_record(aircraft_peripheral_id):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                DELETE FROM aircraft_peripherals
                WHERE aircraft_peripheral_id = :aircraft_peripheral_id
                RETURNING aircraft_peripheral_id
            """),
            {
                "aircraft_peripheral_id": aircraft_peripheral_id
            }
        )

        return result.mappings().first()


