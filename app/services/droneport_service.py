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
DronePort API business rules layer implementation source file.

Author:
DroneNav Project Contributors

Created:
2026-06-04

Notes:
This software is intended to support drone navigation,
route planning, corridor management, and airspace safety
operations. All operational use remains the responsibility
of the aircraft operator and applicable regulatory authorities.
"""


from app.config.constants import (
    DEFAULT_DRONEPORT_STATUS,
    DEFAULT_SURVEY_STATUS,
    DEFAULT_DRONEPORT_DIAMETER_FT,
    DRONEPORT_STATUS_ACTIVE,
)

from app.models.droneport_model import (
    insert_droneport,
    select_droneport,
    select_droneports,
    select_droneports_by_site_id,
    select_droneport_point_containment,
    update_droneport_record,
    patch_droneport_record,
    soft_delete_droneport,
    insert_overlay_review,
)

from app.services.timezone_service import resolve_droneport_timezone
from app.services.timezone_service import derive_timezone_from_coordinates

from app.config.registry import registry_notify


def validate_droneport_payload(data):
    required_fields = [
        "droneport_name",
        "droneport_type",
        "created_by",
        "geometry"
    ]

    for field in required_fields:
        if field not in data or data[field] in ("", None):
            return f"Missing required field: {field}"

    geometry = data["geometry"]

    if geometry.get("type") != "Point":
        return "DronePort geometry must be a Point"

    return None


def validate_droneport_patch(data):
    required_fields = [
        "droneport_name",
        "droneport_type",
        "droneport_diameter_ft"
    ]

    for field in required_fields:
        if field not in data or data[field] in ("", None):
            return f"Missing required field: {field}"

    return None


def validate_timezone_patch(data):
    required_fields = [
        "timezone"
    ]

    for field in required_fields:
        if field not in data or data[field] in ("", None):
            return f"Missing required field: {field}"

    return None


def normalize_droneport_payload(data):
    geometry = data["geometry"]
    coordinates = geometry["coordinates"]

    longitude = coordinates[0]
    latitude = coordinates[1]

    timezone = derive_timezone_from_coordinates(
        longitude=longitude,
        latitude=latitude,
    )

    return {
        "site_id": data.get("site_id"),
        "droneport_name": data["droneport_name"],
        "droneport_type": data["droneport_type"],
        "created_by": data["created_by"],
        "operational_status": DEFAULT_DRONEPORT_STATUS,
        "survey_status": DEFAULT_SURVEY_STATUS,
        "droneport_diameter_ft": data.get(
            "droneport_diameter_ft",
            DEFAULT_DRONEPORT_DIAMETER_FT
        ),
        "timezone": timezone,
        "geometry": geometry,
    }


def normalize_droneport_patch(data):
    return {
        "droneport_name": data["droneport_name"],
        "droneport_type": data["droneport_type"],
        "droneport_diameter_ft": data.get(
            "droneport_diameter_ft",
            DEFAULT_DRONEPORT_DIAMETER_FT
        ),
    }


def normalize_timezone_patch(data):
    geometry = data["geometry"]
    coordinates = geometry["coordinates"]

    timezone = derive_timezone_from_coordinates(
        longitude=coordinates[0],
        latitude=coordinates[1],
    )

    return {
        "timezone": timezone,
    }


def format_droneport(row):
    if row is None:
        return None

    return {
        "site_id": (
            str(row["site_id"])
            if row["site_id"] is not None
            else None
        ),
        "droneport_id": str(row["droneport_id"]),
        "route_node_id": str(row["route_node_id"]),
        "droneport_name": row["droneport_name"],
        "droneport_type": row["droneport_type"],
        "created_by": row["created_by"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "operational_status": row["operational_status"],
        "survey_status": row["survey_status"],
        "last_surveyed_at": row.get("last_surveyed_at").isoformat()
            if row.get("last_surveyed_at") else None,
        "surveyed_by": row.get("surveyed_by"),
        "approved_by": row.get("approved_by"),
        "droneport_diameter_ft": row["droneport_diameter_ft"],
        "timezone": resolve_droneport_timezone(row),
        "geometry": row["geometry"],
    }


def format_droneport_summary(row):
    return {
        "site_id": (
            str(row["site_id"])
            if row["site_id"] is not None
            else None
        ),
        "droneport_id": str(row["droneport_id"]),
        "route_node_id": str(row["route_node_id"]),
        "droneport_name": row["droneport_name"],
        "droneport_type": row["droneport_type"],
        "created_by": row["created_by"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "operational_status": row["operational_status"],
        "survey_status": row["survey_status"],
        "droneport_diameter_ft": row["droneport_diameter_ft"],
        "timezone": resolve_droneport_timezone(row),
        "geometry": row["geometry"],
    }


def create_droneport(data):
    error = validate_droneport_payload(data)

    if error:
        return None, error

    normalized_data = normalize_droneport_payload(data)

    if normalized_data["timezone"] is None:
        return None, (
            "Unable to determine an operational timezone "
            "from the DronePort coordinates"
        )

    droneport_id = insert_droneport(normalized_data)

    insert_overlay_review({
        "overlay_type": "droneport",
        "overlay_id": droneport_id,
        "submitted_by": normalized_data["created_by"],
    })

    return {
        "status": "created",
        "droneport_id": droneport_id,
        "droneport_name": normalized_data["droneport_name"],
    }, None


def get_droneport_by_id(droneport_id):
    row = select_droneport(droneport_id)
    return format_droneport(row)


def get_droneports_by_site_id(site_id):
    rows = select_droneports_by_site_id(site_id)
    return [format_droneport_summary(row) for row in rows]


def get_all_droneports(survey_status):
    rows = select_droneports(survey_status)
    return [format_droneport_summary(row) for row in rows]


def update_droneport(droneport_id, data):
    error = validate_droneport_payload(data)

    if error:
        return None, error

    normalized_data = normalize_droneport_payload(data)
    row = update_droneport_record(droneport_id, normalized_data)

    if row is None:
        return None, "DronePort not found"

    return {
        "status": "updated",
        "droneport_id": str(row["droneport_id"]),
        "droneport_name": row["droneport_name"],
    }, None


def patch_droneport(droneport_id, data):
    error = validate_droneport_patch(data)

    if error:
        return None, error

    normalized_data = normalize_droneport_patch(data)
    row = patch_droneport_record(droneport_id, normalized_data)

    if row is None:
        return None, "DronePort not found"

    return {
        "status": "updated",
        "droneport_id": str(row["droneport_id"]),
        "droneport_name": row["droneport_name"],
    }, None


def delete_droneport(droneport_id, deleted_by):
    row = soft_delete_droneport(droneport_id, deleted_by)

    if row is not None:
        registry_notify("droneport", droneport_id, "deleted")

        return {
            "status": "deleted",
            "droneport_id": str(row["droneport_id"]),
        }, 200

    droneport = select_droneport(droneport_id)

    if droneport is None:
        return {
            "status": "error",
            "message": "DronePort not found"
        }, 404

    if droneport["operational_status"] == DRONEPORT_STATUS_ACTIVE:
        return {
            "status": "error",
            "message": "An Active DronePort must be deactivated before it can be deleted."
        }, 409

    return {
        "status": "error",
        "message": "DronePort could not be deleted."
    }, 409


def validate_droneport_point_containment_payload(data):
    required_fields = [
        "latitude",
        "longitude",
    ]

    for field in required_fields:
        if field not in data or data[field] in ("", None):
            return f"Missing required field: {field}"

    try:
        latitude = float(data["latitude"])
        longitude = float(data["longitude"])
    except (TypeError, ValueError):
        return "latitude and longitude must be numeric"

    if latitude < -90 or latitude > 90:
        return "latitude must be between -90 and 90"

    if longitude < -180 or longitude > 180:
        return "longitude must be between -180 and 180"

    return None

def normalize_droneport_point_containment_payload(data):
    return {
        "latitude": float(data["latitude"]),
        "longitude": float(data["longitude"]),
    }

def format_droneport_point_containment(row):
    if row is None:
        return None

    return {
        "droneport_id": str(row["droneport_id"]),
        "inside": row["inside"],
        "distance_ft": round(float(row["distance_ft"]), 3),
        "radius_ft": round(float(row["radius_ft"]), 3),
        "center": {
            "latitude": float(row["center_latitude"]),
            "longitude": float(row["center_longitude"]),
        },
    }

def evaluate_point_in_droneport(droneport_id, data):
    error = validate_droneport_point_containment_payload(data)

    if error:
        return None, error

    normalized_data = (
        normalize_droneport_point_containment_payload(data)
    )

    row = select_droneport_point_containment(
        droneport_id,
        normalized_data,
    )

    if row is None:
        return None, "DronePort not found"

    return format_droneport_point_containment(row), None


