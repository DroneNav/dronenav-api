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
Aircraft Peripheral Service API object model implementation source file.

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



from pathlib import Path
from uuid import UUID

from app.models.aircraft_model import (
    select_aircraft_record,
)

from app.models.aircraft_peripheral_model import (
    insert_aircraft_peripheral_record,
    select_aircraft_peripheral_record,
    select_aircraft_peripheral_records,
    patch_aircraft_peripheral_record,
    delete_aircraft_peripheral_record,
)

from app.navproxy.peripheral.profile_loader import (
    PeripheralProfileLoadError,
    load_profile_repository,
    resolve_profile,
)

from app.navproxy.peripheral.profile_validator import (
    PeripheralProfileValidationError,
    PeripheralParameterValidationError,
    validate_profile,
    validate_parameter_values,
)

from app.navproxy.tooling.compile_command import (
    load_yaml_file,
)


METADATA_PATH = (
    Path(__file__).resolve().parents[1]
    / "navproxy"
    / "tooling"
    / "metadata"
    / "mavlink_commands.yaml"
)


def validate_aircraft_peripheral_payload(data):
    if not isinstance(data, dict):
        return "Payload must be an object"

    required_fields = [
        "aircraft_id",
        "peripheral_name",
        "profile_id",
        "profile_version",
        "installation_parameters",
        "created_by",
    ]

    for field in required_fields:
        if field not in data or data[field] is None:
            return f"Missing required field: {field}"

    allowed_fields = set(required_fields) | {
        "safety_critical",
        "operational_status",
    }

    for field in data:
        if field not in allowed_fields:
            return f"Invalid field: {field}"

    try:
        UUID(str(data["aircraft_id"]))
    except (ValueError, TypeError, AttributeError):
        return "aircraft_id must be a valid UUID"

    return validate_aircraft_peripheral_values(data)


def validate_aircraft_peripheral_values(data):
    text_fields = [
        "peripheral_name",
        "profile_id",
        "profile_version",
        "created_by",
        "updated_by",
    ]

    for field in text_fields:
        if field not in data:
            continue

        value = data[field]

        if not isinstance(value, str) or not value.strip():
            return f"{field} must be a non-empty string"

    length_limits = {
        "peripheral_name": 150,
        "created_by": 100,
        "updated_by": 100,
    }

    for field, maximum_length in length_limits.items():
        if field in data and len(data[field]) > maximum_length:
            return (
                f"{field} must not exceed "
                f"{maximum_length} characters"
            )

    if "safety_critical" in data:
        if not isinstance(data["safety_critical"], bool):
            return "safety_critical must be a boolean"

    if "operational_status" in data:
        if data["operational_status"] not in (
            "active",
            "inactive",
        ):
            return "operational_status must be active or inactive"

    return None


def validate_aircraft_peripheral_patch(data):
    if not isinstance(data, dict) or not data:
        return "PATCH payload cannot be empty"

    if "updated_by" not in data:
        return "Missing required field: updated_by"

    allowed_fields = {
        "peripheral_name",
        "profile_id",
        "profile_version",
        "installation_parameters",
        "safety_critical",
        "operational_status",
        "updated_by",
    }

    for field in data:
        if field not in allowed_fields:
            return f"Invalid field for patch: {field}"

    if not set(data) - {"updated_by"}:
        return "PATCH payload contains no configuration changes"

    return validate_aircraft_peripheral_values(data)


def validate_installation_configuration(
    profile_id,
    profile_version,
    installation_parameters,
):
    try:
        profile = resolve_profile(
            profile_id,
            profile_version,
        )

        command_metadata = load_yaml_file(METADATA_PATH)

        validate_profile(
            profile=profile,
            command_metadata=command_metadata,
        )

        resolved_parameters = validate_parameter_values(
            definitions=profile["installation_parameters"],
            supplied_values=installation_parameters,
            context="Peripheral installation",
        )

    except (
        PeripheralProfileLoadError,
        PeripheralProfileValidationError,
        PeripheralParameterValidationError,
    ) as exc:
        return None, str(exc)

    return resolved_parameters, None


def format_aircraft_peripheral(row):
    if row is None:
        return None

    return {
        "aircraft_peripheral_id": str(
            row["aircraft_peripheral_id"]
        ),
        "aircraft_id": str(row["aircraft_id"]),
        "peripheral_name": row["peripheral_name"],
        "profile_id": row["profile_id"],
        "profile_version": row["profile_version"],
        "installation_parameters": row["installation_parameters"],
        "safety_critical": row["safety_critical"],
        "operational_status": row["operational_status"],
        "created_at": (
            row["created_at"].isoformat()
            if row["created_at"] else None
        ),
        "created_by": row["created_by"],
        "updated_at": (
            row["updated_at"].isoformat()
            if row["updated_at"] else None
        ),
        "updated_by": row["updated_by"],
    }


def create_aircraft_peripheral(data):
    error = validate_aircraft_peripheral_payload(data)

    if error:
        return None, error

    aircraft = select_aircraft_record(data["aircraft_id"])

    if aircraft is None:
        return None, "Aircraft not found"

    resolved_parameters, error = validate_installation_configuration(
        data["profile_id"],
        data["profile_version"],
        data["installation_parameters"],
    )

    if error:
        return None, error

    normalized_data = dict(data)

    normalized_data["installation_parameters"] = resolved_parameters

    aircraft_peripheral_id = insert_aircraft_peripheral_record(
        normalized_data
    )

    return {
        "status": "created",
        "aircraft_peripheral_id": str(aircraft_peripheral_id),
    }, None


def get_aircraft_peripheral_by_id(aircraft_peripheral_id):
    row = select_aircraft_peripheral_record(
        aircraft_peripheral_id
    )

    return format_aircraft_peripheral(row)


def get_aircraft_peripherals_by_aircraft(aircraft_id):
    rows = select_aircraft_peripheral_records(aircraft_id)

    return [
        format_aircraft_peripheral(row)
        for row in rows
    ]


def patch_aircraft_peripheral(aircraft_peripheral_id, data):
    error = validate_aircraft_peripheral_patch(data)

    if error:
        return None, error

    existing = select_aircraft_peripheral_record(
        aircraft_peripheral_id
    )

    if existing is None:
        return None, "Aircraft Peripheral not found"

    aircraft = select_aircraft_record(existing["aircraft_id"])

    if aircraft is None:
        return None, "Aircraft not found"

    profile_id = data.get(
        "profile_id",
        existing["profile_id"],
    )

    profile_version = data.get(
        "profile_version",
        existing["profile_version"],
    )

    installation_parameters = data.get(
        "installation_parameters",
        existing["installation_parameters"],
    )

    resolved_parameters, error = validate_installation_configuration(
        profile_id,
        profile_version,
        installation_parameters,
    )

    if error:
        return None, error

    normalized_data = dict(data)

    normalized_data["profile_id"] = profile_id
    normalized_data["profile_version"] = profile_version
    normalized_data["installation_parameters"] = resolved_parameters

    row = patch_aircraft_peripheral_record(
        aircraft_peripheral_id,
        normalized_data,
    )

    if row is None:
        return None, "Aircraft Peripheral not found"

    return {
        "status": "updated",
        "aircraft_peripheral_id": str(
            row["aircraft_peripheral_id"]
        ),
    }, None


def delete_aircraft_peripheral(aircraft_peripheral_id):
    row = delete_aircraft_peripheral_record(
        aircraft_peripheral_id
    )

    if row is None:
        return None, "Aircraft Peripheral not found"

    return {
        "status": "deleted",
        "aircraft_peripheral_id": str(
            row["aircraft_peripheral_id"]
        ),
    }, None


def get_peripheral_profiles():
    profiles = load_profile_repository()

    command_metadata = load_yaml_file(METADATA_PATH)

    results = []

    for profile_key in sorted(profiles):
        profile = profiles[profile_key]

        validate_profile(
            profile=profile,
            command_metadata=command_metadata,
        )

        results.append(profile)

    return results


def get_peripheral_profile(profile_id, profile_version):
    profile = resolve_profile(
        profile_id,
        profile_version,
    )

    command_metadata = load_yaml_file(METADATA_PATH)

    validate_profile(
        profile=profile,
        command_metadata=command_metadata,
    )

    return profile

