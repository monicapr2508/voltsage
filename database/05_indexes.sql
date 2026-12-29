-- ============================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Intelligence System
-- File: 05_indexes.sql
-- Purpose: Partial unique integrity index, foreign-key join indexes,
--          time-series analytical indexes, and lightweight BRIN indexes.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Partial Unique Index (At most 1 default battery model per vehicle model)
--    Combined with the deferred triggers in 04_triggers.sql, this guarantees
--    EXACTLY 1 approved default battery model at COMMIT.
-- ----------------------------------------------------------------------------
CREATE UNIQUE INDEX uq_vbc_one_default_per_vehicle_model
    ON vehicle_battery_compatibility (vehicle_model_id)
    WHERE is_default = TRUE;

-- ----------------------------------------------------------------------------
-- 2. Foreign Key & Join Indexes
--    (PostgreSQL does not automatically index foreign keys.)
-- ----------------------------------------------------------------------------
CREATE INDEX idx_vbc_battery_model
    ON vehicle_battery_compatibility (battery_model_id);

CREATE INDEX idx_customers_primary_location
    ON customers (primary_location_id);

CREATE INDEX idx_batteries_model
    ON batteries (battery_model_id);

CREATE INDEX idx_vehicles_model
    ON vehicles (vehicle_model_id);

CREATE INDEX idx_vehicles_customer
    ON vehicles (customer_id);

CREATE INDEX idx_vehicles_home_location
    ON vehicles (home_location_id);

CREATE INDEX idx_vba_vehicle
    ON vehicle_battery_assignments (vehicle_id);

CREATE INDEX idx_vba_battery
    ON vehicle_battery_assignments (battery_id);

CREATE INDEX idx_vba_service_record
    ON vehicle_battery_assignments (service_record_id)
    WHERE service_record_id IS NOT NULL;

CREATE INDEX idx_service_records_vehicle_date
    ON service_records (vehicle_id, service_date DESC);

CREATE INDEX idx_service_records_location
    ON service_records (location_id);

CREATE INDEX idx_service_records_assignment
    ON service_records (assignment_id)
    WHERE assignment_id IS NOT NULL;

CREATE INDEX idx_warranty_claims_assignment
    ON warranty_claims (assignment_id);

CREATE INDEX idx_warranty_claims_service_record
    ON warranty_claims (service_record_id)
    WHERE service_record_id IS NOT NULL;

CREATE INDEX idx_warranty_claims_status_date
    ON warranty_claims (claim_status, filed_date DESC);

-- ----------------------------------------------------------------------------
-- 3. Time-Series & Analytical Composite Indexes (for SQL & Power BI queries)
-- ----------------------------------------------------------------------------
CREATE INDEX idx_charging_battery_start_desc
    ON charging_records (battery_id, session_start_at DESC);

CREATE INDEX idx_charging_charger_type_start
    ON charging_records (charger_type, session_start_at);

CREATE INDEX idx_charging_location
    ON charging_records (location_id)
    WHERE location_id IS NOT NULL;

CREATE INDEX idx_bhr_battery_recorded_desc
    ON battery_health_readings (battery_id, recorded_at DESC);

-- ----------------------------------------------------------------------------
-- 4. Optional BRIN Indexes for Large Chronological Fact Tables
--    Tiny disk footprint; great once datasets scale to hundreds of thousands
--    or millions of chronologically ordered rows.
-- ----------------------------------------------------------------------------
CREATE INDEX idx_charging_session_start_brin
    ON charging_records USING brin (session_start_at);

CREATE INDEX idx_bhr_recorded_at_brin
    ON battery_health_readings USING brin (recorded_at);