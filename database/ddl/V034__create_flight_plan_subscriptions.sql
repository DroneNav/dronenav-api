-----------------------------------------------------------------
-- Flight Plan lifecycle notification subscriptions.
--
-- A Flight Plan may have zero, one or multiple subscribers.
-- Each subscription applies to all Flight Execution Records
-- associated with the Flight Plan.
-----------------------------------------------------------------

CREATE TABLE flight_plan_subscriptions (

    subscription_id UUID PRIMARY KEY DEFAULT uuidv7(),

    flight_plan_id UUID NOT NULL,

    subscriber_name VARCHAR(64) NOT NULL,

    callback_url TEXT NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_flight_plan_subscription
        UNIQUE (flight_plan_id, subscriber_name)
);
