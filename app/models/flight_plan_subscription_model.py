"""
DroneNav - Flight Plan subscription persistence model.
"""

from sqlalchemy import text

from app.config.database import engine


def insert_flight_plan_subscription(
    connection,
    flight_plan_id,
    subscriber_name,
    callback_url,
):
    result = connection.execute(
        text("""
            INSERT INTO flight_plan_subscriptions (
                flight_plan_id,
                subscriber_name,
                callback_url
            )
            VALUES (
                :flight_plan_id,
                :subscriber_name,
                :callback_url
            )
            RETURNING
                subscription_id,
                flight_plan_id,
                subscriber_name,
                callback_url,
                created_at
        """),
        {
            "flight_plan_id": flight_plan_id,
            "subscriber_name": subscriber_name,
            "callback_url": callback_url,
        },
    )

    return dict(result.mappings().one())


def select_flight_plan_subscriptions(flight_plan_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    subscription_id,
                    flight_plan_id,
                    subscriber_name,
                    callback_url,
                    created_at
                FROM flight_plan_subscriptions
                WHERE flight_plan_id = :flight_plan_id
                ORDER BY subscriber_name
            """),
            {
                "flight_plan_id": flight_plan_id,
            },
        )

        return [
            dict(row)
            for row in result.mappings().all()
        ]
