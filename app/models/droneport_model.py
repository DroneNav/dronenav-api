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
DronePort API oject model implementation source file.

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


import json

from sqlalchemy import text

from app.config.constants import (
    DEFAULT_SRID,
    DRONEPORT_STATUS_DELETED,
    DRONEPORT_STATUS_INACTIVE,
    DRONEPORT_STATUS_ACTIVE,
    DRONEPORT_LANDING_SPACE_STATUS_ACTIVE,
    SURVEY_STATUS_APPROVED,
    SURVEY_STATUS_NOT_SURVEYED
)

from app.config.database import engine 

def insert_droneport(data):
    with engine.begin() as connection:

        existing_route_node_result = connection.execute(
            text("""
                SELECT
                    route_node_id,
                    site_id
                FROM route_nodes
                WHERE ST_DWithin(
                    geometry::geography,
                    ST_SetSRID(
                        ST_GeomFromGeoJSON(:geometry),
                        :srid
                    )::geography,
                    :snap_distance_meters
                )
            """),
            {
                "geometry": json.dumps(data["geometry"]),
                "srid": DEFAULT_SRID,
                "snap_distance_meters": 0.1,
            }
        )

        existing_route_nodes = (
            existing_route_node_result.mappings().all()
        )

        if len(existing_route_nodes) > 1:
            raise RuntimeError(
                "Multiple Route Nodes exist at the DronePort coordinate."
            )

        if len(existing_route_nodes) == 1:
            route_node_id = existing_route_nodes[0]["route_node_id"]
            route_node_site_id = existing_route_nodes[0]["site_id"]
            requested_site_id = data.get("site_id")

            if (
                requested_site_id is not None
                and route_node_site_id is not None
                and str(requested_site_id) != str(route_node_site_id)
            ):
                raise RuntimeError(
                    "DronePort Site does not match the existing Route Node Site."
                )

            data["site_id"] = route_node_site_id

            existing_droneport_result = connection.execute(
                text("""
                    SELECT
                        droneport_id
                    FROM droneports
                    WHERE route_node_id = :route_node_id
                """),
                {
                    "route_node_id": route_node_id,
                }
            )

            if existing_droneport_result.first() is not None:
                raise RuntimeError(
                    "A DronePort already exists at this Route Node."
                )

        else:
            route_node_result = connection.execute(
                text("""
                    INSERT INTO route_nodes (
                        site_id,
                        geometry
                    )
                    VALUES (
                        :site_id,
                        ST_SetSRID(
                            ST_GeomFromGeoJSON(:geometry),
                            :srid
                        )
                    )
                    RETURNING route_node_id
                """),
                {
                    "site_id": data.get("site_id"),
                    "geometry": json.dumps(data["geometry"]),
                    "srid": DEFAULT_SRID,
                }
            )

            route_node_id = route_node_result.scalar()

        result = connection.execute(
            text("""
                INSERT INTO droneports (
                    site_id,
                    route_node_id,
                    droneport_name,
                    droneport_type,
                    created_by,
                    operational_status,
                    survey_status,
                    droneport_diameter_ft,
                    timezone,
                    geometry 
                )
                VALUES (
                    :site_id,
                    :route_node_id,
                    :droneport_name,
                    :droneport_type,
                    :created_by,
                    :operational_status,
                    :survey_status,
                    :droneport_diameter_ft,
                    :timezone,
                    ST_SetSRID(
                        ST_GeomFromGeoJSON(:geometry),
                        :srid
                    )
                )
                RETURNING droneport_id
            """),
            {
                **data,
                "route_node_id": route_node_id,
                "geometry": json.dumps(data["geometry"]),
                "srid": DEFAULT_SRID,
            }
        )

        droneport_id = result.scalar()

        connection.execute(
            text("""
                INSERT INTO droneport_landing_spaces (
                    droneport_id,
                    geometry,
                    heading_degrees,
                    charging_capable,
                    operational_status,
                    created_by
                )
                VALUES (
                    :droneport_id,
                    ST_SetSRID(
                        ST_GeomFromGeoJSON(:geometry),
                        :srid
                    ),
                    0,
                    FALSE,
                    :operational_status,
                    :created_by
                )
            """),
            {
                "droneport_id": droneport_id,
                "geometry": json.dumps(data["geometry"]),
                "srid": DEFAULT_SRID,
                "operational_status": (
                    DRONEPORT_LANDING_SPACE_STATUS_ACTIVE
                ),
                "created_by": data["created_by"],
            }
        )

        return str(droneport_id)


def insert_overlay_review(data):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                INSERT INTO overlay_reviews (
                    overlay_type,
                    overlay_id,
                    submitted_by
                )
                VALUES (
                    :overlay_type,
                    :overlay_id,
                    :submitted_by
                )
                RETURNING review_id
            """),
            data
        )

        return str(result.scalar())


def select_droneport(droneport_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    droneport_id,
                    site_id,
                    route_node_id,
                    droneport_name,
                    droneport_type,
                    created_by,
                    created_at,
                    operational_status,
                    survey_status,
                    last_surveyed_at,
                    surveyed_by,
                    approved_by,
                    droneport_diameter_ft,
                    timezone,
                    ST_X(geometry) AS longitude,
                    ST_Y(geometry) AS latitude,
                    ST_AsGeoJSON(geometry)::json AS geometry
                FROM droneports 
                WHERE droneport_id = :droneport_id
                  AND operational_status <> :deleted_status
            """),
            {
                "droneport_id": droneport_id,
                "deleted_status": DRONEPORT_STATUS_DELETED,
            }
        )

        return result.mappings().first()


def select_droneport_by_route_node_id(route_node_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    droneport_id,
                    site_id,
                    route_node_id,
                    droneport_name,
                    droneport_type,
                    created_by,
                    created_at,
                    operational_status,
                    survey_status,
                    last_surveyed_at,
                    surveyed_by,
                    approved_by,
                    droneport_diameter_ft,
                    timezone,
                    ST_X(geometry) AS longitude,
                    ST_Y(geometry) AS latitude,
                    ST_AsGeoJSON(geometry)::json AS geometry
                FROM droneports
                WHERE route_node_id = :route_node_id
                  AND operational_status <> :deleted_status
            """),
            {
                "route_node_id": route_node_id,
                "deleted_status": DRONEPORT_STATUS_DELETED,
            }
        )

        return result.mappings().first()


def select_droneports(survey_status=None):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    droneport_id,
                    site_id,
                    route_node_id,
                    droneport_name,
                    droneport_type,
                    created_by,
                    created_at,
                    operational_status,
                    survey_status,
                    droneport_diameter_ft,
                    timezone,
                    ST_X(geometry) AS longitude,
                    ST_Y(geometry) AS latitude,
                    ST_AsGeoJSON(geometry)::json AS geometry
                FROM droneports
                WHERE operational_status <> :deleted_status
                  AND (
                      :survey_status IS NULL
                      OR survey_status = :survey_status
                  )
                ORDER BY created_at DESC
            """),
            {
                "deleted_status": DRONEPORT_STATUS_DELETED,
                "survey_status": survey_status,
            }
        )

        return result.mappings().all()


def select_droneports_by_site_id(site_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    droneport_id,
                    site_id,
                    route_node_id,
                    droneport_name,
                    droneport_type,
                    created_by,
                    created_at,
                    operational_status,
                    survey_status,
                    droneport_diameter_ft,
                    timezone,
                    ST_X(geometry) AS longitude,
                    ST_Y(geometry) AS latitude,
                    ST_AsGeoJSON(geometry)::json AS geometry
                FROM droneports
                WHERE operational_status <> :deleted_status
                  AND site_id = :site_id
                ORDER BY created_at DESC
            """),
            {
                "site_id": site_id,
                "deleted_status": DRONEPORT_STATUS_DELETED,
            }
        )

        return result.mappings().all()


def update_droneport_record(droneport_id, data):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE droneports
                SET
                    droneport_name = :droneport_name,
                    droneport_type = :droneport_type,
                    created_by = :created_by,
                    droneport_diameter_ft = :droneport_diameter_ft
                WHERE droneport_id = :droneport_id
                RETURNING droneport_id, droneport_name
            """),
            {
                **data,
                "droneport_id": droneport_id,
            }
        )

        return result.mappings().first()


def patch_droneport_record(droneport_id, data):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE droneports
                SET
                    droneport_name = :droneport_name,
                    droneport_type = :droneport_type,
                    droneport_diameter_ft = :droneport_diameter_ft
                WHERE droneport_id = :droneport_id
                RETURNING droneport_id, droneport_name
            """),
            {
                **data,
                "droneport_id": droneport_id,
            }
        )

        return result.mappings().first()


def soft_delete_droneport(droneport_id, deleted_by):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE droneports
                SET
                    operational_status = :status,
                    deleted_at = now(),
                    deleted_by = :deleted_by
                WHERE droneport_id = :droneport_id
                  AND operational_status = :inactive_status
                RETURNING droneport_id
            """),
            {
                "droneport_id": droneport_id,
                "status": DRONEPORT_STATUS_DELETED,
                "inactive_status": DRONEPORT_STATUS_INACTIVE,
                "deleted_by": deleted_by,
            }
        )

        return result.mappings().first()


def approve_droneport(droneport_id, approved_by):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE droneports
                SET
                    survey_status = :status,
                    approved_by = :approved_by
                WHERE droneport_id = :droneport_id
                RETURNING droneport_id, approved_by
            """),
            {
                "droneport_id": droneport_id,
                "approved_by": approved_by,
                "status": SURVEY_STATUS_APPROVED
            }
        )

        return result.mappings().first()


def reject_droneport(droneport_id):
    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE droneports
                SET
                    survey_status = :status,
                    approved_by = NULL
                WHERE droneport_id = :droneport_id
                RETURNING droneport_id
            """),
            {
                "droneport_id": droneport_id,
                "status": SURVEY_STATUS_NOT_SURVEYED
            }
        )

        return result.mappings().first()


def request_droneport_changes(droneport_id):
    return reject_droneport(droneport_id)


def submit_droneport(droneport_id):
    return reject_droneport(droneport_id)


def select_droneports_by_site(site_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    droneport_id,
                    site_id,
                    route_node_id,
                    timezone,
                    created_at
                FROM droneports
                WHERE site_id = :site_id
                  AND operational_status <> :deleted_status
                ORDER BY created_at ASC
            """),
            {
                "site_id": site_id,
                "deleted_status": DRONEPORT_STATUS_DELETED,
            },
        )

        return [
            dict(record)
            for record in result.mappings().all()
        ]


def select_droneport_point_containment(
    droneport_id,
    data,
):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                WITH point AS (
                    SELECT ST_SetSRID(
                        ST_MakePoint(
                            :longitude,
                            :latitude
                        ),
                        :srid
                    ) AS geometry
                )
                SELECT
                    d.droneport_id,
                    ST_DWithin(
                        d.geometry::geography,
                        point.geometry::geography,
                        (
                            d.droneport_diameter_ft
                            / 2.0
                        ) * 0.3048
                    ) AS inside,
                    ST_Distance(
                        d.geometry::geography,
                        point.geometry::geography
                    ) / 0.3048 AS distance_ft,
                    d.droneport_diameter_ft / 2.0 AS radius_ft,
                    ST_Y(d.geometry) AS center_latitude,
                    ST_X(d.geometry) AS center_longitude
                FROM droneports AS d
                CROSS JOIN point
                WHERE d.droneport_id = :droneport_id
                  AND d.operational_status <> :deleted_status
            """),
            {
                "droneport_id": droneport_id,
                "longitude": data["longitude"],
                "latitude": data["latitude"],
                "srid": DEFAULT_SRID,
                "deleted_status": DRONEPORT_STATUS_DELETED,
            }
        )

        return result.mappings().first()

