-- DroneNav - Drone Navigation Network System
-- Copyright (C) 2026 DroneNav Project
-- SPDX-License-Identifier: AGPL-3.0-or-later
-- Create persistent aircraft peripheral configuration records.

CREATE TABLE aircraft_peripherals (
    aircraft_peripheral_id uuid NOT NULL DEFAULT uuidv7(),
    aircraft_id uuid NOT NULL,
    peripheral_name varchar(150) NOT NULL,
    profile_id text NOT NULL,
    profile_version text NOT NULL,
    installation_parameters jsonb NOT NULL,
    safety_critical boolean NOT NULL DEFAULT false,
    operational_status varchar(20) NOT NULL DEFAULT 'inactive',
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by varchar(100) NOT NULL,
    updated_at timestamptz,
    updated_by varchar(100),

    CONSTRAINT aircraft_peripherals_pkey
        PRIMARY KEY (aircraft_peripheral_id),

    CONSTRAINT fk_aircraft_peripherals_aircraft
        FOREIGN KEY (aircraft_id)
        REFERENCES aircraft (aircraft_id),

    CONSTRAINT chk_aircraft_peripherals_operational_status
        CHECK (operational_status IN ('active', 'inactive')),

    CONSTRAINT chk_aircraft_peripherals_installation_parameters
        CHECK (jsonb_typeof(installation_parameters) = 'object')
);

CREATE INDEX idx_aircraft_peripherals_aircraft_id
    ON aircraft_peripherals (aircraft_id);

