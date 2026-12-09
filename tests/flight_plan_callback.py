import hmac
import os

from flask import Blueprint, current_app, jsonify, request


flight_plan_callback_bp = Blueprint(
    "flight_plan_test_callback",
    __name__,
)


@flight_plan_callback_bp.route(
    "/tests/flight-plan-status-callback",
    methods=["POST"],
)
def receive_flight_plan_status():

    expected_token = os.getenv(
        "TEST_HARNESS_STATUS_CALLBACK_TOKEN"
    )

    if not expected_token:
        return jsonify({
            "error": "Callback token not configured."
        }), 503

    received_token = request.headers.get(
        "X-DroneNav-Callback-Token",
        "",
    )

    if not hmac.compare_digest(
        expected_token.encode("utf-8"),
        received_token.encode("utf-8"),
    ):
        return jsonify({
            "error": "Unauthorized callback."
        }), 401

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid notification payload."
        }), 400

    flight_execution_id = data.get("flight_execution_id")
    status = data.get("status")
    occurred_at = data.get("occurred_at")

    if not all(
        isinstance(value, str) and value.strip()
        for value in (
            flight_execution_id,
            status,
            occurred_at,
        )
    ):
        return jsonify({
            "error": "Missing or invalid notification fields."
        }), 400

    current_app.logger.info(
        "Test harness notification received: "
        "execution=%s status=%s occurred_at=%s",
        flight_execution_id,
        status,
        occurred_at,
    )

    return jsonify({
        "status": "received"
    }), 200

