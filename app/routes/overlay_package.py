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
Flask route implementation source file for a site based overlay package.

Author:
DroneNav Project Contributors

Created:
2026-06-11

Notes:
This software is intended to support drone navigation,
route planning, corridor management, and airspace safety
operations. All operational use remains the responsibility
of the aircraft operator and applicable regulatory authorities.
"""


from flask import Blueprint, jsonify, request
from flask_cors import CORS

from app.services.site_service import (
    get_site_by_id,
)
from app.services.zone_service import (
    get_zones_by_site_id,
)
from app.services.droneport_service import (
    get_droneports_by_site_id,
)
from app.services.route_service import (
    get_routes_by_site_id,
)
from app.services.obstacle_service import (
    get_obstacles_by_site_id,
)
from app.services.overlay_package_service import (
    get_site_package,
    survey_overlay_package,
    survey_overlay,
    expire_survey_overlay_package,
    expire_survey_overlay,
    approve_site_review_package,
    reject_site_review_package,
)


overlay_package_bp = Blueprint("overlay_package", __name__)

CORS(
    overlay_package_bp,
    resources={
        r"/api/*": {
            "origins": [
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ],
            "methods": ["POST", "GET", "OPTIONS"],
            "allow_headers": ["Content-Type", "Authorization"],
        }
    },
)


@overlay_package_bp.route("/api/sites/<site_id>/context", methods=["GET", "OPTIONS"])
def get_site_context_route(site_id):

    if request.method == "OPTIONS":
        return "", 204

    site = get_site_by_id(site_id)

    if site is None:
        return jsonify({
            "status": "error",
            "message": "Site not found"
        }), 404

    zones = get_zones_by_site_id(site_id)
    droneports = get_droneports_by_site_id(site_id)
    routes = get_routes_by_site_id(site_id)
    obstacles = get_obstacles_by_site_id(site_id)

    return jsonify({
        "site": site,
        "zones": zones or [],
        "droneports": droneports or [],
        "routes": routes or [],
        "obstacles": obstacles or [],
    })


@overlay_package_bp.route("/api/sites/<site_id>/package", methods=["GET", "OPTIONS"])
def get_site_package_route(site_id):

    if request.method == "OPTIONS":
        return "", 204

    package, error = get_site_package(site_id)

    if error:
        return jsonify({
            "status": "error",
            "message": error
        }), 404

    return jsonify(package)


@overlay_package_bp.route("/api/governance/sites/<site_id>/survey-package", methods=["POST", "OPTIONS"])
def survey_package_route(site_id):

    if request.method == "OPTIONS":
        return "", 204

    data = request.get_json() or {}

    result, error = survey_overlay_package(site_id, data)

    if error:
        if isinstance(error, dict):
            return jsonify({
                "status": "error",
                **error,
            }), 400

        return jsonify({
            "status": "error",
            "message": error
        }), 400

    return jsonify(result), 200


@overlay_package_bp.route("/api/governance/overlays/<overlay_type>/<overlay_id>/survey", methods=["POST", "OPTIONS"])
def survey_overlay_route(overlay_type, overlay_id):

    if request.method == "OPTIONS":
        return "", 204

    data = request.get_json() or {}

    result, error = survey_overlay(overlay_type, overlay_id, data)

    if error:
        return jsonify({
            "status": "error",
            "message": error
        }), 400

    return jsonify(result), 200

@overlay_package_bp.route("/api/governance/sites/<site_id>/expire-survey-package", methods=["POST", "OPTIONS"])
def expire_survey_package_route(site_id):

    if request.method == "OPTIONS":
        return "", 204

    result, error = expire_survey_overlay_package(site_id)

    if error:
        return jsonify({
            "status": "error",
            "message": error
        }), 400

    return jsonify(result), 200


@overlay_package_bp.route("/api/governance/overlays/<overlay_type>/<overlay_id>/expire-survey", methods=["POST", "OPTIONS"])
def expire_survey_overlay_route(overlay_type, overlay_id):

    if request.method == "OPTIONS":
        return "", 204

    result, error = expire_survey_overlay(overlay_type, overlay_id)

    if error:
        return jsonify({
            "status": "error",
            "message": error
        }), 400

    return jsonify(result), 200


@overlay_package_bp.route("/api/governance/sites/<site_id>/approve-package", methods=["POST", "OPTIONS"])
def approve_site_review_package_route(site_id):

    if request.method == "OPTIONS":
        return "", 204

    data = request.get_json() or {}

    result, error = approve_site_review_package(site_id, data)

    if error:
        if isinstance(error, dict):
            return jsonify({
                "status": "error",
                **error,
            }), 400

        return jsonify({
            "status": "error",
            "message": error
        }), 400

    return jsonify(result), 200


@overlay_package_bp.route("/api/governance/sites/<site_id>/reject-package", methods=["POST", "OPTIONS"])
def reject_site_review_package_route(site_id):

    if request.method == "OPTIONS":
        return "", 204

    data = request.get_json() or {}

    result, error = reject_site_review_package(site_id, data)

    if error:
        if isinstance(error, dict):
            return jsonify({
                "status": "error",
                **error,
            }), 400

        return jsonify({
            "status": "error",
            "message": error
        }), 400

    return jsonify(result), 200

