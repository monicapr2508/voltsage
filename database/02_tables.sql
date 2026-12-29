-- ============================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Intelligence System
-- File: 02_tables.sql
-- Purpose: Create all 12 core, catalog, bridge, and fact tables with primary
--          keys and column types. All FKs, CHECKs, UNIQUEs, and EXCLUDE
--          constraints are applied in 03_constraints.sql.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- TIER 0: Independent Reference Tables
-- ----------------------------------------------------------------------------

CREATE TABLE locations (
    location_id      INT            GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_name    VARCHAR(120)   NOT NULL,
    location_type    VARCHAR(30)    NOT NULL,
    city             VARCHAR(80)    NOT NULL,
    state_province   VARCHAR(80)    NOT NULL,
    country          VARCHAR(60)    NOT NULL,
    postal_code      VARCHAR(20),
    latitude         NUMERIC(9,6),
    longitude        NUMERIC(9,6),
    climate_zone     VARCHAR(30),
    is_active        BOOLEAN        NOT NULL DEFAULT TRUE
);

COMMENT ON TABLE locations IS
    'Service centers, dealerships, charging hubs, and depots.';

CREATE TABLE battery_models (
    battery_model_id             INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    model_code                   VARCHAR(40)   NOT NULL,
    manufacturer                 VARCHAR(80)   NOT NULL,
    chemistry                    VARCHAR(30)   NOT NULL,
    nominal_capacity_kwh         NUMERIC(6,2)  NOT NULL,
    nominal_voltage_v            NUMERIC(6,1)  NOT NULL,
    max_charge_rate_kw           NUMERIC(6,1)  NOT NULL,
    warranty_years               SMALLINT      NOT NULL,
    warranty_km                  INT           NOT NULL,
    warranty_soh_threshold_pct   NUMERIC(5,2)  NOT NULL
);

COMMENT ON TABLE battery_models IS
    'Static engineering specifications and standard warranty limits per battery pack design.';

CREATE TABLE vehicle_models (
    vehicle_model_id   INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    make               VARCHAR(60)   NOT NULL,
    model_name         VARCHAR(80)   NOT NULL,
    trim_level         VARCHAR(60)   NOT NULL,
    model_year         SMALLINT      NOT NULL,
    body_type          VARCHAR(30)   NOT NULL
);

COMMENT ON TABLE vehicle_models IS
    'Static catalog of EV models. Default battery pack is enforced via vehicle_battery_compatibility.';

-- ----------------------------------------------------------------------------
-- TIER 1: Dependent Catalogs & Core Parties/Assets
-- ----------------------------------------------------------------------------

CREATE TABLE vehicle_battery_compatibility (
    vehicle_model_id       INT           NOT NULL,
    battery_model_id       INT           NOT NULL,
    is_default             BOOLEAN       NOT NULL DEFAULT FALSE,
    compatibility_status   VARCHAR(20)   NOT NULL DEFAULT 'approved',
    effective_from         DATE          NOT NULL,
    effective_to           DATE,
    PRIMARY KEY (vehicle_model_id, battery_model_id)
);

COMMENT ON TABLE vehicle_battery_compatibility IS
    'Approved vehicle-to-battery model pairings with effective date windows.';

CREATE TABLE customers (
    customer_id           INT            GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_type         VARCHAR(20)    NOT NULL,
    full_name_or_org      VARCHAR(150)   NOT NULL,
    email                 VARCHAR(255)   NOT NULL,
    primary_location_id   INT,
    created_at            TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE customers IS
    'Individual owners, fleet accounts, and lease customers.';

CREATE TABLE batteries (
    battery_id            INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    serial_number         VARCHAR(50)   NOT NULL,
    battery_model_id      INT           NOT NULL,
    manufacturing_date    DATE          NOT NULL,
    manufacturing_plant   VARCHAR(80),
    battery_status        VARCHAR(25)   NOT NULL DEFAULT 'in_stock'
);

COMMENT ON TABLE batteries IS
    'Physical serialized battery packs tracked from factory to recycling.';

-- ----------------------------------------------------------------------------
-- TIER 2: Individual Vehicles
-- ----------------------------------------------------------------------------

CREATE TABLE vehicles (
    vehicle_id           INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vin                  VARCHAR(17)   NOT NULL,
    vehicle_model_id     INT           NOT NULL,
    customer_id          INT           NOT NULL,
    home_location_id     INT           NOT NULL,
    manufacturing_date   DATE          NOT NULL,
    delivery_date        DATE          NOT NULL,
    vehicle_status       VARCHAR(20)   NOT NULL DEFAULT 'active'
);

COMMENT ON TABLE vehicles IS
    'Individual EVs identified by 17-character VIN.';

-- ----------------------------------------------------------------------------
-- TIER 3: Temporal Lifecycle Bridge
-- ----------------------------------------------------------------------------

CREATE TABLE vehicle_battery_assignments (
    assignment_id          INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id             INT           NOT NULL,
    battery_id             INT           NOT NULL,
    installed_at           TIMESTAMPTZ   NOT NULL,
    removed_at             TIMESTAMPTZ,
    -- Half-open UTC timestamp range [installed_at, removed_at).
    -- NULL removed_at maps to 'infinity' so active assignments cannot overlap future/past ones.
    assignment_period      TSTZRANGE     GENERATED ALWAYS AS (
        tstzrange(installed_at, COALESCE(removed_at, 'infinity'::TIMESTAMPTZ), '[)')
    ) STORED,
    install_odometer_km    INT           NOT NULL,
    removal_odometer_km    INT,
    assignment_reason      VARCHAR(30)   NOT NULL,
    removal_reason         VARCHAR(40),
    service_record_id      INT
);

COMMENT ON TABLE vehicle_battery_assignments IS
    'Temporal history tracking which battery pack was installed in which vehicle and when.';

-- ----------------------------------------------------------------------------
-- TIER 4: High-Volume Telemetry & Operational Fact Tables
-- ----------------------------------------------------------------------------

CREATE TABLE charging_records (
    charging_record_id     BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    battery_id             INT            NOT NULL,
    location_id            INT,
    session_start_at       TIMESTAMPTZ    NOT NULL,
    session_end_at         TIMESTAMPTZ    NOT NULL,
    charger_type           VARCHAR(20)    NOT NULL,
    start_soc_pct          NUMERIC(5,2)   NOT NULL,
    end_soc_pct            NUMERIC(5,2)   NOT NULL,
    energy_delivered_kwh   NUMERIC(7,3)   NOT NULL,
    avg_power_kw           NUMERIC(6,2)   NOT NULL,
    max_battery_temp_c     NUMERIC(5,2),
    ambient_temp_c         NUMERIC(5,2)
);

COMMENT ON TABLE charging_records IS
    'Individual AC/DC charging sessions anchored directly to the physical battery pack.';

CREATE TABLE battery_health_readings (
    health_reading_id          BIGINT         GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    battery_id                 INT            NOT NULL,
    recorded_at                TIMESTAMPTZ    NOT NULL,
    odometer_km                INT            NOT NULL,
    soh_pct                    NUMERIC(5,2)   NOT NULL,
    measured_capacity_kwh      NUMERIC(6,2)   NOT NULL,
    cycle_count                INT            NOT NULL,
    internal_resistance_mohm   NUMERIC(7,3),
    cell_voltage_delta_mv      NUMERIC(6,2),
    avg_operating_temp_c       NUMERIC(5,2),
    source_type                VARCHAR(25)    NOT NULL
);

COMMENT ON TABLE battery_health_readings IS
    'Periodic State of Health (SOH) and diagnostic snapshots for each battery pack.';

CREATE TABLE service_records (
    service_record_id   INT                 GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id          INT                 NOT NULL,
    assignment_id       INT,
    battery_id          INT,
    location_id         INT                 NOT NULL,
    service_date        DATE                NOT NULL,
    odometer_km         INT                 NOT NULL,
    service_type        VARCHAR(30)         NOT NULL,
    fault_code          VARCHAR(30),
    labor_cost          NUMERIC(10,2)       NOT NULL DEFAULT 0.00,
    parts_cost          NUMERIC(10,2)       NOT NULL DEFAULT 0.00,
    currency_code       iso_4217_currency   NOT NULL DEFAULT 'USD',
    technician_notes    TEXT
);

COMMENT ON TABLE service_records IS
    'Maintenance, diagnostic, repair, and battery swap visits.';

CREATE TABLE warranty_claims (
    claim_id                INT                 GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_number            VARCHAR(30)         NOT NULL,
    assignment_id           INT                 NOT NULL,
    vehicle_id              INT                 NOT NULL,
    battery_id              INT                 NOT NULL,
    service_record_id       INT,
    filed_date              DATE                NOT NULL,
    resolved_date           DATE,
    claim_reason            VARCHAR(40)         NOT NULL,
    soh_at_claim_pct        NUMERIC(5,2),
    odometer_at_claim_km    INT                 NOT NULL,
    claim_status            VARCHAR(20)         NOT NULL DEFAULT 'submitted',
    claimed_amount          NUMERIC(10,2)       NOT NULL,
    approved_amount         NUMERIC(10,2),
    currency_code           iso_4217_currency   NOT NULL DEFAULT 'USD',
    is_post_removal_claim   BOOLEAN             NOT NULL DEFAULT FALSE,
    post_removal_reason     VARCHAR(40)
);

COMMENT ON TABLE warranty_claims IS
    'Warranty claims linked to a verified vehicle-battery assignment with explicit currency and grace-period tracking.';