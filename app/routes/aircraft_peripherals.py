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
Aircraft Peripheral Endpoints API object model implementation source file.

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

from uuid import UUID

from flask import jsonify, request

from app.routes.aircraft import aircraft_bp

from app.services.aircraft_service import (
    get_aircraft_by_id,
)

from app.services.aircraft_peripheral_service import (
    create_aircraft_peripheral,
    get_aircraft_peripheral_by_id,
    get_aircraft_peripherals_by_aircraft,
    patch_aircraft_peripheral,
    delete_aircraft_peripheral,
    get_peripheral_profiles,
    get_peripheral_profile,
)

from app.navproxy.peripheral.profile_loader import (
    PeripheralProfileLoadError,
)

from app.navproxy.peripheral.profile_validator import (
    PeripheralProfileValidationError,
)


def peripheral_error(message, status_code=400):
    return jsonify({
        "status": "error",
        "message": message,
    }), status_code


def validate_uuid(value, field_name):
    try:
        UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return f"{field_name} must be a valid UUID"

    return None


def resolve_aircraft_peripheral(aircraft_id, peripheral_id):
    error = validate_uuid(aircraft_id, "aircraft_id")

    if error:
        return None, peripheral_error(error)

    error = validate_uuid(
        peripheral_id,
        "aircraft_peripheral_id",
    )

    if error:
        return None, peripheral_error(error)

    peripheral = get_aircraft_peripheral_by_id(peripheral_id)

    if (
        peripheral is None
        or UUID(peripheral["aircraft_id"]) != UUID(aircraft_id)
    ):
        return None, peripheral_error(
            "Aircraft Peripheral not found",
            404,
        )

    return peripheral, None


@aircraft_bp.route(
    "/api/aircraft/<aircraft_id>/peripherals",
    methods=["GET", "OPTIONS"]
)
def get_aircraft_peripherals_route(aircraft_id):

    if request.method == "OPTIONS":
        return "", 204

    error = validate_uuid(aircraft_id, "aircraft_id")

    if error:
        return peripheral_error(error)

    if get_aircraft_by_id(aircraft_id) is None:
        return peripheral_error("Aircraft not found", 404)

    peripherals = get_aircraft_peripherals_by_aircraft(
        aircraft_id
    )

    return jsonify({
        "peripherals": peripherals,
    })


@aircraft_bp.route(
    "/api/aircraft/<aircraft_id>/peripherals",
    methods=["POST", "OPTIONS"]
)
def create_aircraft_peripheral_route(aircraft_id):

    if request.method == "OPTIONS":
        return "", 204

    error = validate_uuid(aircraft_id, "aircraft_id")

    if error:
        return peripheral_error(error)

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return peripheral_error("Payload must be an object")

    if "aircraft_id" in data:
        return peripheral_error(
            "aircraft_id must be specified in the URL"
        )

    data["aircraft_id"] = aircraft_id

    result, error = create_aircraft_peripheral(data)

    if error:
        status_code = (
            404 if error == "Aircraft not found" else 400
        )

        return peripheral_error(error, status_code)

    return jsonify(result), 201


@aircraft_bp.route(
    "/api/aircraft/<aircraft_id>/peripherals/<peripheral_id>",
    methods=["GET", "OPTIONS"]
)
def get_aircraft_peripheral_route(
    aircraft_id,
    peripheral_id,
):

    if request.method == "OPTIONS":
        return "", 204

    peripheral, error = resolve_aircraft_peripheral(
        aircraft_id,
        peripheral_id,
    )

    if error:
        return error

    return jsonify(peripheral)


@aircraft_bp.route(
    "/api/aircraft/<aircraft_id>/peripherals/<peripheral_id>",
    methods=["PATCH", "OPTIONS"]
)
def patch_aircraft_peripheral_route(
    aircraft_id,
    peripheral_id,
):

    if request.method == "OPTIONS":
        return "", 204

    peripheral, error = resolve_aircraft_peripheral(
        aircraft_id,
        peripheral_id,
    )

    if error:
        return error

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return peripheral_error("Payload must be an object")

    result, error = patch_aircraft_peripheral(
        peripheral_id,
        data,
    )

    if error:
        status_code = (
            404 if error in (
                "Aircraft not found",
                "Aircraft Peripheral not found",
            ) else 400
        )

        return peripheral_error(error, status_code)

    return jsonify(result)


@aircraft_bp.route(
    "/api/aircraft/<aircraft_id>/peripherals/<peripheral_id>",
    methods=["DELETE", "OPTIONS"]
)
def delete_aircraft_peripheral_route(
    aircraft_id,
    peripheral_id,
):

    if request.method == "OPTIONS":
        return "", 204

    peripheral, error = resolve_aircraft_peripheral(
        aircraft_id,
        peripheral_id,
    )

    if error:
        return error

    result, error = delete_aircraft_peripheral(
        peripheral_id
    )

    if error:
        return peripheral_error(error, 404)

    return jsonify(result)


@aircraft_bp.route(
    "/api/aircraft/peripheral-profiles",
    methods=["GET", "OPTIONS"]
)
def get_peripheral_profiles_route():

    if request.method == "OPTIONS":
        return "", 204

    try:
        profiles = get_peripheral_profiles()

    except (
        PeripheralProfileLoadError,
        PeripheralProfileValidationError,
    ):
        return peripheral_error(
            "Peripheral Profile repository unavailable",
            500,
        )

    return jsonify({
        "profiles": profiles,
    })


@aircraft_bp.route(
    "/api/aircraft/peripheral-profiles/<profile_id>/<profile_version>",
    methods=["GET", "OPTIONS"]
)
def get_peripheral_profile_route(
    profile_id,
    profile_version,
):

    if request.method == "OPTIONS":
        return "", 204

    try:
        profiles = get_peripheral_profiles()

    except (
        PeripheralProfileLoadError,
        PeripheralProfileValidationError,
    ):
        return peripheral_error(
            "Peripheral Profile repository unavailable",
            500,
        )

    for profile in profiles:
        if (
            profile["profile_id"] == profile_id
            and profile["profile_version"] == profile_version
        ):
            return jsonify(profile)

    return peripheral_error(
        "Peripheral Profile not found",
        404,
    )

