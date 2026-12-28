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
Route API business rules layer implementation source file.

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
    DEFAULT_MINIMUM_AIRCRAFT_WEIGHT_LBS,
    DEFAULT_MAXIMUM_AIRCRAFT_WEIGHT_LBS,
    DEFAULT_MINIMUM_SEGMENT_COUNT,
    DEFAULT_ROUTE_DIRECTION,
    DEFAULT_ROUTE_BUFFERED,
    DEFAULT_ROUTE_STATUS,
    DEFAULT_SURVEY_STATUS,
    ROUTE_STATUS_ACTIVE,
    MINIMUM_LONGITUDINAL_SEPARATION_FT,
    ROUTE_DIRECTION_FORWARD,
    ROUTE_DIRECTION_REVERSE,
    ROUTE_DIRECTION_BIDIRECTIONAL,
)

from app.models.overlay_package_model import (
    get_site_context_record,
)

from app.models.route_model import (
    count_routes_for_route_node,
    insert_route,
    select_route,
    select_routes,
    select_routes_by_site_id,
    select_route_segment_conformance,
    select_route_segment_boundary_crossing,
    select_transition_point_containment,
    select_coordinate_distance,
    split_route_segment_record,
    update_route_record,
    patch_route_record,
    soft_delete_route,
    insert_overlay_review,
)

from app.models.route_model import (
    count_incident_segments_for_route_node,
)
from app.models.droneport_model import (
    select_droneport_by_route_node_id,
)

from app.models.route_model import (
    select_route_waypoint_for_update,
    resolve_or_create_route_node,
    insert_route_node_connection,
)
from app.config.database import engine

from app.models.geospatial_model import (
    select_geometry_length_feet,
    select_route_holding_coordinate,
)

from app.services.elevation_service import (
    resolve_coordinate_elevations,
)


def validate_route_create_payload(data):
    required_fields = [
        "route_name",
        "route_type",
        "created_by",
        "geometry",
        "segment_attributes",
    ]

    for field in required_fields:
        if field not in data or data[field] in ("", None):
            return f"Missing required field: {field}"

    validation_data = {
        **data,
        "origin_route_node_id": "create",
        "destination_route_node_id": "create",
    }

    return validate_route_payload(validation_data)


def validate_route_payload(data):
    required_fields = [
        "origin_route_node_id",
        "destination_route_node_id",
        "route_name",
        "route_type",
        "created_by",
        "geometry",
        "segment_attributes",
    ]

    for field in required_fields:
        if field not in data or data[field] in ("", None):
            return f"Missing required field: {field}"

    if not isinstance(data["segment_attributes"], list):
        return "segment_attributes must be an array"

    geometry = data["geometry"]

    if geometry.get("type") != "LineString":
        return "Route geometry must be a LineString"

    coordinates = geometry.get("coordinates", [])

    if not isinstance(coordinates, list):
        return "Route coordinates must be an array"

    segment_count = len(coordinates) - 1

    if segment_count < DEFAULT_MINIMUM_SEGMENT_COUNT:
        return (
            f"Route must contain at least "
            f"{DEFAULT_MINIMUM_SEGMENT_COUNT} segments"
        )

    if len(data["segment_attributes"]) != segment_count:
        return (
            f"segment_attributes must contain "
            f"{segment_count} entries"
        )

    for segment_index, attributes in enumerate(
        data["segment_attributes"]
    ):
        if not isinstance(attributes, dict):
            return (
                f"segment_attributes[{segment_index}] "
                "must be an object"
            )

        failsafe_coordinate = attributes.get(
            "failsafe_coordinate"
        )

        if failsafe_coordinate is None:
            continue

        if (
            not isinstance(failsafe_coordinate, list)
            or len(failsafe_coordinate) != 2
            or not all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                for value in failsafe_coordinate
            )
        ):
            return (
                f"segment_attributes[{segment_index}]."
                "failsafe_coordinate must be "
                "[longitude, latitude]"
            )

        longitude = failsafe_coordinate[0]
        latitude = failsafe_coordinate[1]

        if longitude < -180 or longitude > 180:
            return (
                f"segment_attributes[{segment_index}]."
                "failsafe_coordinate longitude is invalid"
            )

        if latitude < -90 or latitude > 90:
            return (
                f"segment_attributes[{segment_index}]."
                "failsafe_coordinate latitude is invalid"
            )

    route_length = select_geometry_length_feet(
        geometry
    )

    if route_length is None:
        return "Unable to determine Route geometry length"

    length_ft = route_length.get("length_ft")

    if length_ft is None:
        return "Unable to determine Route geometry length"

    if float(length_ft) < MINIMUM_LONGITUDINAL_SEPARATION_FT:
        return (
            f"Route must be at least "
            f"{MINIMUM_LONGITUDINAL_SEPARATION_FT} feet long"
        )

    return None


def validate_route_segment_conformance_payload(data):
    required_fields = [
        "latitude",
        "longitude",
        "start_latitude",
        "start_longitude",
        "end_latitude",
        "end_longitude",
        "route_width_ft",
    ]

    for field in required_fields:
        if field not in data or data[field] is None:
            return f"Missing required field: {field}"

    return None


def normalize_route_segment_conformance_payload(data):
    return {
        "latitude": float(data["latitude"]),
        "longitude": float(data["longitude"]),
        "start_latitude": float(data["start_latitude"]),
        "start_longitude": float(data["start_longitude"]),
        "end_latitude": float(data["end_latitude"]),
        "end_longitude": float(data["end_longitude"]),
        "route_width_ft": float(data["route_width_ft"]),
    }


def normalize_route_create_payload(data):
    return {
        "origin_site_id": None,
        "destination_site_id": None,
        "route_name": data["route_name"],
        "route_type": data["route_type"],
        "created_by": data["created_by"],
        "operational_status": DEFAULT_ROUTE_STATUS,
        "survey_status": DEFAULT_SURVEY_STATUS,
        "minimum_aircraft_weight_lbs": data.get(
            "minimum_aircraft_weight_lbs",
            DEFAULT_MINIMUM_AIRCRAFT_WEIGHT_LBS
        ),
        "maximum_aircraft_weight_lbs": data.get(
            "maximum_aircraft_weight_lbs",
            DEFAULT_MAXIMUM_AIRCRAFT_WEIGHT_LBS
        ),
        "direction": data.get(
            "direction",
            DEFAULT_ROUTE_DIRECTION
        ),
        "maximum_aircraft_capacity": data.get(
            "maximum_aircraft_capacity",
            DEFAULT_ROUTE_BUFFERED
        ),
        "geometry": data["geometry"],
        "segment_attributes": data["segment_attributes"],
    }


def normalize_route_payload(data):
    return {
        "origin_site_id": data.get("origin_site_id"),
        "destination_site_id": data.get("destination_site_id"),
        "origin_route_node_id": data["origin_route_node_id"],
        "destination_route_node_id": data["destination_route_node_id"],
        "route_name": data["route_name"],
        "route_type": data["route_type"],
        "created_by": data["created_by"],
        "operational_status": DEFAULT_ROUTE_STATUS,
        "survey_status": DEFAULT_SURVEY_STATUS,
	"minimum_aircraft_weight_lbs": data.get(
	    "minimum_aircraft_weight_lbs",
	    DEFAULT_MINIMUM_AIRCRAFT_WEIGHT_LBS
	),
	"maximum_aircraft_weight_lbs": data.get(
	    "maximum_aircraft_weight_lbs",
	    DEFAULT_MAXIMUM_AIRCRAFT_WEIGHT_LBS
	),
	"direction": data.get(
	    "direction",
	    DEFAULT_ROUTE_DIRECTION
	),
	"maximum_aircraft_capacity": data.get(
	    "maximum_aircraft_capacity",
	    DEFAULT_ROUTE_BUFFERED
	),
	"geometry": data["geometry"],
	"segment_attributes": data["segment_attributes"],
    }


def evaluate_route_segment_conformance(data):
    error = validate_route_segment_conformance_payload(data)

    if error:
        return None, error

    normalized_data = normalize_route_segment_conformance_payload(data)

    row = select_route_segment_conformance(normalized_data)

    if row is None:
        return None, "Route segment conformance could not be evaluated"

    return {
        "inside": bool(row["inside"]),
        "distance_ft": round(float(row["distance_ft"]), 3),
        "half_width_ft": round(float(row["half_width_ft"]), 3),
    }, None


def evaluate_route_segment_boundary_crossing(data):
    row = select_route_segment_boundary_crossing(data)

    if row is None:
        return None, "Route segment boundary crossing could not be evaluated"

    return {
        "crossed": bool(row["crossed"]),
    }, None


def evaluate_transition_point_containment(data):
    """Evaluate whether a point is inside a derived transition circle."""

    row = select_transition_point_containment(data)

    return {
        "inside": bool(row["inside"]),
    }, None


def get_coordinate_distance(data):
    """Return the distance between two coordinates in feet."""

    row = select_coordinate_distance(data)

    if row is None:
        return None, "Could not calculate coordinate distance."

    return {
        "distance_ft": round(float(row["distance_ft"]), 3),
    }, None


def validate_route_patch(data):

    if not isinstance(data, dict):
        return "Patch payload must be an object"

    if not data:
        return "Patch payload cannot be empty"

    allowed_fields = {
        "route_name",
        "route_type",
        "minimum_aircraft_weight_lbs",
        "maximum_aircraft_weight_lbs",
        "maximum_aircraft_capacity",
        "direction",
        "segment_attributes",
    }

    for field in data:
        if field not in allowed_fields:
            return f"Unsupported patch field: {field}"

    if "segment_attributes" in data:
        if not isinstance(data["segment_attributes"], list):
            return "segment_attributes must be an array"

    return None


def normalize_route_patch(data):

    allowed_fields = {
        "route_name",
        "route_type",
        "minimum_aircraft_weight_lbs",
        "maximum_aircraft_weight_lbs",
        "maximum_aircraft_capacity",
        "direction",
        "segment_attributes",
    }

    return {
        field: data[field]
        for field in allowed_fields
        if field in data
    }


def format_route(row):
    if row is None:
        return None

    return {
        "route_id": str(row["route_id"]),
        "origin_site_id": (
            str(row["origin_site_id"])
            if row["origin_site_id"] is not None
            else None
        ),
        "destination_site_id": (
            str(row["destination_site_id"])
            if row["destination_site_id"] is not None
            else None
        ),
        "origin_route_node_id": str(row["origin_route_node_id"]),
        "destination_route_node_id": str(row["destination_route_node_id"]),
        "route_name": row["route_name"],
        "route_type": row["route_type"],
        "created_by": row["created_by"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "operational_status": row["operational_status"],
        "survey_status": row["survey_status"],
        "last_surveyed_at": row.get("last_surveyed_at").isoformat()
            if row.get("last_surveyed_at") else None,
        "surveyed_by": row.get("surveyed_by"),
        "approved_by": row.get("approved_by"),
        "minimum_aircraft_weight_lbs": row["minimum_aircraft_weight_lbs"],
        "maximum_aircraft_weight_lbs": row["maximum_aircraft_weight_lbs"],
        "direction": row["direction"],
        "maximum_aircraft_capacity": row["maximum_aircraft_capacity"],
        "geometry": row["geometry"],
        "segment_attributes": row["segment_attributes"],
    }


def format_route_summary(row):
    return {
        "route_id": str(row["route_id"]),
        "origin_site_id": (
            str(row["origin_site_id"])
            if row["origin_site_id"] is not None
            else None
        ),
        "destination_site_id": (
            str(row["destination_site_id"])
            if row["destination_site_id"] is not None
            else None
        ),
        "origin_route_node_id": str(row["origin_route_node_id"]),
        "destination_route_node_id": str(row["destination_route_node_id"]),
        "route_name": row["route_name"],
        "route_type": row["route_type"],
        "created_by": row["created_by"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "operational_status": row["operational_status"],
        "survey_status": row["survey_status"],
        "minimum_aircraft_weight_lbs": row["minimum_aircraft_weight_lbs"],
        "maximum_aircraft_weight_lbs": row["maximum_aircraft_weight_lbs"],
        "direction": row["direction"],
        "maximum_aircraft_capacity": row["maximum_aircraft_capacity"],
        "geometry": row["geometry"],
        "segment_attributes": row["segment_attributes"],
    }


def create_route(data):
    error = validate_route_create_payload(data)

    if error:
        return None, error

    normalized_data = normalize_route_create_payload(data)

    normalized_data = enrich_route_segment_elevations(
        normalized_data
    )

    normalized_data = enrich_route_holding_coordinates(
        normalized_data
    )

    route_id = insert_route(normalized_data)

    insert_overlay_review({
        "overlay_type": "route",
        "overlay_id": route_id,
        "submitted_by": normalized_data["created_by"],
    })

    return {
        "status": "created",
        "route_id": route_id,
        "route_name": normalized_data["route_name"],
    }, None


def get_route_by_id(route_id):
    row = select_route(route_id)
    return format_route(row)


def get_routes_by_site_id(site_id):
    rows = select_routes_by_site_id(site_id)
    return [format_route_summary(row) for row in rows]


def get_contained_routes_by_site_id(site_id):
    rows = select_routes_by_site_id(site_id, contained_only=True)
    return [format_route_summary(row) for row in rows]


def get_route_context(route_id):

    route = get_route_by_id(route_id)

    if route is None:
        return None, "Route not found"

    origin_site_id = route["origin_site_id"]
    destination_site_id = route["destination_site_id"]

    site_ids = []

    if origin_site_id is not None:
        site_ids.append(origin_site_id)

    if (
        destination_site_id is not None
        and destination_site_id not in site_ids
    ):
        site_ids.append(destination_site_id)

    contexts = []

    for site_id in site_ids:
        context, error = get_site_context_record(
            site_id=site_id
        )

        if error:
            return None, error

        contexts.append(
            format_site_context(context)
        )

    return {
        "contexts": contexts,
        "selected_route_id": route_id,
    }, None


def format_site_context(context):

    if context is None:
        return None

    return {
        "site": format_context_site(context.get("site")),
        "zones": format_context_zones(context.get("zones", [])),
        "droneports": format_context_droneports(context.get("droneports", [])),
        "routes": format_context_routes(context.get("routes", [])),
        "obstacles": format_context_obstacles(context.get("obstacles", [])),
    }


def format_context_zones(zones):

    return [format_context_zone(zone) for zone in zones]


def format_context_droneports(droneports):

    return [format_context_droneport(droneport) for droneport in droneports]


def format_context_routes(routes):

    return [format_context_route(route) for route in routes]


def format_context_site(site):

    if site is None:
        return None

    return {
        "site_id": str(site["site_id"]),
        "site_name": site["site_name"],
        "site_type": site["site_type"],
        "geometry": site["geometry"],
    }


def format_context_zone(zone):

    return {
        "zone_id": str(zone["zone_id"]),
        "site_id": str(zone["site_id"]),
        "zone_name": zone["zone_name"],
        "zone_type": zone["zone_type"],
        "geometry": zone["geometry"],
    }


def format_context_droneport(droneport):

    return {
        "droneport_id": str(droneport["droneport_id"]),
        "site_id": (
            str(droneport["site_id"])
            if droneport["site_id"] is not None
            else None
        ),
        "droneport_name": droneport["droneport_name"],
        "droneport_type": droneport["droneport_type"],
        "droneport_diameter_ft": droneport["droneport_diameter_ft"],
        "geometry": droneport["geometry"],
    }


def format_context_route(route):

    return {
        "route_id": str(route["route_id"]),
        "origin_site_id": (
            str(route["origin_site_id"])
            if route["origin_site_id"] is not None
            else None
        ),
        "destination_site_id": (
            str(route["destination_site_id"])
            if route["destination_site_id"] is not None
            else None
        ),
        "route_name": route["route_name"],
        "route_type": route["route_type"],
        "direction": route["direction"],
        "geometry": route["geometry"],
    }


def format_context_obstacles(obstacles):

    return [format_context_obstacle(obstacle) for obstacle in obstacles]


def format_context_obstacle(obstacle):

    return {
        "obstacle_id": str(obstacle["obstacle_id"]),
        "site_id": str(obstacle["site_id"]),
        "obstacle_name": obstacle["obstacle_name"],
        "obstacle_type": obstacle["obstacle_type"],
        "source": obstacle["source"],
        "maximum_height_agl_ft": obstacle["maximum_height_agl_ft"],
        "description": obstacle["description"],
        "geometry": obstacle["geometry"],
    }


def get_all_routes(survey_status):
    rows = select_routes(survey_status)
    return [format_route_summary(row) for row in rows]


def amend_route_existing_waypoint(
    route_id,
    waypoint_index,
):
    with engine.begin() as connection:
        longitude, latitude = (
            select_route_waypoint_for_update(
                connection,
                route_id,
                waypoint_index,
            )
        )

        route_node_id, site_id = (
            resolve_or_create_route_node(
                connection,
                longitude,
                latitude,
            )
        )

        result = insert_route_node_connection(
            connection,
            route_id,
            route_node_id,
            waypoint_index,
        )

        return result, None


def split_route_segment(
    route_id,
    segment_index,
    longitude,
    latitude,
):
    result = split_route_segment_record(
        route_id=route_id,
        segment_index=segment_index,
        longitude=longitude,
        latitude=latitude,
    )

    return result, None


def update_route(route_id, data):
    error = validate_route_payload(data)

    if error:
        return None, error

    normalized_data = normalize_route_payload(data)
    row = update_route_record(route_id, normalized_data)

    if row is None:
        return None, "Route not found"

    return {
        "status": "updated",
        "route_id": str(row["route_id"]),
        "route_name": row["route_name"],
    }, None


def patch_route(route_id, data):
    error = validate_route_patch(data)

    if error:
        return None, error

    normalized_data = normalize_route_patch(data)
    row = patch_route_record(route_id, normalized_data)

    if row is None:
        return None, "Route not found"

    return {
        "status": "updated",
        "route_id": str(row["route_id"]),
        "route_name": row["route_name"],
    }, None


def delete_route(route_id, deleted_by):
    row = soft_delete_route(route_id, deleted_by)

    if row is not None:
        return {
            "status": "deleted",
            "route_id": str(row["route_id"]),
        }, 200

    route = select_route(route_id)

    if route is None:
        return {
            "status": "error",
            "message": "Route not found"
        }, 404

    if route["operational_status"] == ROUTE_STATUS_ACTIVE:
        return {
            "status": "error",
            "message": "An Active Route must be deactivated before it can be deleted."
        }, 409

    return {
        "status": "error",
        "message": "Route could not be deleted."
    }, 409


def enrich_route_segment_elevations(data):
    coordinates = data["geometry"]["coordinates"]
    segment_attributes = data["segment_attributes"]

    elevations = resolve_coordinate_elevations(
        coordinates[1:]
    )

    for index, elevation in enumerate(elevations):
        if elevation is None:
            continue

        segment_attributes[index]["ground_elevation_ft"] = (
            elevation["ground_elevation_ft"]
        )

    return data


def enrich_route_holding_coordinates(data):
    coordinates = data["geometry"]["coordinates"]
    segment_attributes = data["segment_attributes"]
    direction = data["direction"]

    if direction in (
        ROUTE_DIRECTION_FORWARD,
        ROUTE_DIRECTION_BIDIRECTIONAL,
    ):
        holding_coordinate = select_route_holding_coordinate(
            coordinates[-1],
            coordinates[-2],
            segment_attributes[0]["route_width_ft"],
        )

        if holding_coordinate is None:
            raise ValueError(
                "Final Route segment is shorter than holding setback"
            )

        segment_attributes[-1][
            "forward_holding_coordinate"
        ] = holding_coordinate

    if direction in (
        ROUTE_DIRECTION_REVERSE,
        ROUTE_DIRECTION_BIDIRECTIONAL,
    ):
        holding_coordinate = select_route_holding_coordinate(
            coordinates[0],
            coordinates[1],
            segment_attributes[0]["route_width_ft"],
        )

        if holding_coordinate is None:
            raise ValueError(
                "Initial Route segment is shorter than holding setback"
            )

        segment_attributes[0][
            "reverse_holding_coordinate"
        ] = holding_coordinate

    return data


def is_managed_intersection(route_node_id):
    incident_segments = count_incident_segments_for_route_node(
        route_node_id
    )

    if incident_segments < 3:
        return False

    return (
        select_droneport_by_route_node_id(route_node_id)
        is not None
    )

