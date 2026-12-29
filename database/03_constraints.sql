-- ============================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Intelligence System
-- File: 03_constraints.sql
-- Purpose: Apply all UNIQUE, CHECK, FOREIGN KEY (including deferred circular
--          composite FK), and GiST EXCLUDE constraints.

ALTER TABLE locations
    ADD CONSTRAINT chk_locations_type
        CHECK (location_type IN ('service_center', 'dealership', 'charging_hub', 'depot')),
    ADD CONSTRAINT chk_locations_lat
        CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    ADD CONSTRAINT chk_locations_lon
        CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180);

-- ----------------------------------------------------------------------------
-- 2. BATTERY_MODELS
-- ----------------------------------------------------------------------------
ALTER TABLE battery_models
    ADD CONSTRAINT uq_battery_models_code UNIQUE (model_code),
    ADD CONSTRAINT chk_battery_models_chemistry
        CHECK (chemistry IN ('LFP', 'NMC', 'NCA', 'LMO', 'Solid-State')),
    ADD CONSTRAINT chk_battery_models_capacity
        CHECK (nominal_capacity_kwh > 0),
    ADD CONSTRAINT chk_battery_models_voltage
        CHECK (nominal_voltage_v > 0),
    ADD CONSTRAINT chk_battery_models_charge_rate
        CHECK (max_charge_rate_kw > 0),
    ADD CONSTRAINT chk_battery_models_warranty_years
        CHECK (warranty_years > 0),
    ADD CONSTRAINT chk_battery_models_warranty_km
        CHECK (warranty_km > 0),
    ADD CONSTRAINT chk_battery_models_soh_threshold
        CHECK (warranty_soh_threshold_pct BETWEEN 50 AND 100);

-- ----------------------------------------------------------------------------
-- 3. VEHICLE_MODELS
-- ----------------------------------------------------------------------------
ALTER TABLE vehicle_models
    ADD CONSTRAINT uq_vehicle_models_natural
        UNIQUE (make, model_name, trim_level, model_year),
    ADD CONSTRAINT chk_vehicle_models_year
        CHECK (model_year >= 2010);

-- ----------------------------------------------------------------------------
-- 4. VEHICLE_BATTERY_COMPATIBILITY
-- ----------------------------------------------------------------------------
ALTER TABLE vehicle_battery_compatibility
    ADD CONSTRAINT fk_vbc_vehicle_model
        FOREIGN KEY (vehicle_model_id)
        REFERENCES vehicle_models (vehicle_model_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_vbc_battery_model
        FOREIGN KEY (battery_model_id)
        REFERENCES battery_models (battery_model_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_vbc_status
        CHECK (compatibility_status IN ('approved', 'deprecated', 'recalled')),
    ADD CONSTRAINT chk_vbc_dates
        CHECK (effective_to IS NULL OR effective_to >= effective_from);

-- ----------------------------------------------------------------------------
-- 5. CUSTOMERS
-- ----------------------------------------------------------------------------
ALTER TABLE customers
    ADD CONSTRAINT uq_customers_email UNIQUE (email),
    ADD CONSTRAINT fk_customers_primary_location
        FOREIGN KEY (primary_location_id)
        REFERENCES locations (location_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_customers_type
        CHECK (customer_type IN ('individual', 'fleet', 'lease'));

-- ----------------------------------------------------------------------------
-- 6. BATTERIES
-- ----------------------------------------------------------------------------
ALTER TABLE batteries
    ADD CONSTRAINT uq_batteries_serial UNIQUE (serial_number),
    ADD CONSTRAINT fk_batteries_model
        FOREIGN KEY (battery_model_id)
        REFERENCES battery_models (battery_model_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_batteries_status
        CHECK (battery_status IN (
            'in_stock', 'installed', 'under_inspection',
            'refurbished', 'recycled', 'decommissioned'
        ));

-- ----------------------------------------------------------------------------
-- 7. VEHICLES
-- ----------------------------------------------------------------------------
ALTER TABLE vehicles
    ADD CONSTRAINT uq_vehicles_vin UNIQUE (vin),
    ADD CONSTRAINT chk_vehicles_vin_length CHECK (LENGTH(vin) = 17),
    ADD CONSTRAINT fk_vehicles_model
        FOREIGN KEY (vehicle_model_id)
        REFERENCES vehicle_models (vehicle_model_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_vehicles_customer
        FOREIGN KEY (customer_id)
        REFERENCES customers (customer_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_vehicles_home_location
        FOREIGN KEY (home_location_id)
        REFERENCES locations (location_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_vehicles_dates
        CHECK (delivery_date >= manufacturing_date),
    ADD CONSTRAINT chk_vehicles_status
        CHECK (vehicle_status IN ('active', 'in_service', 'retired', 'totaled'));

-- ----------------------------------------------------------------------------
-- 8. VEHICLE_BATTERY_ASSIGNMENTS
--    (service_record_id FK is intentionally added in Section 12 after
--     service_records has its composite UNIQUE key.)
-- ----------------------------------------------------------------------------
ALTER TABLE vehicle_battery_assignments
    -- Target for composite FKs from service_records and warranty_claims
    ADD CONSTRAINT uq_vba_assignment_vehicle_battery
        UNIQUE (assignment_id, vehicle_id, battery_id),
    ADD CONSTRAINT fk_vba_vehicle
        FOREIGN KEY (vehicle_id)
        REFERENCES vehicles (vehicle_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_vba_battery
        FOREIGN KEY (battery_id)
        REFERENCES batteries (battery_id)
        ON DELETE RESTRICT,
    -- Explicit chronology check before exclusion constraint evaluates
    ADD CONSTRAINT chk_vba_dates
        CHECK (removed_at IS NULL OR removed_at > installed_at),
    ADD CONSTRAINT chk_vba_install_odometer
        CHECK (install_odometer_km >= 0),
    ADD CONSTRAINT chk_vba_removal_odometer
        CHECK (removal_odometer_km IS NULL OR removal_odometer_km >= install_odometer_km),
    ADD CONSTRAINT chk_vba_assignment_reason
        CHECK (assignment_reason IN (
            'factory_original', 'warranty_replacement',
            'customer_paid_swap', 'refurbished_swap'
        )),
    ADD CONSTRAINT chk_vba_removal_reason
        CHECK (removal_reason IS NULL OR removal_reason IN (
            'soh_degradation', 'thermal_fault', 'cell_imbalance',
            'physical_damage', 'recall', 'vehicle_retired'
        )),
    -- State parity: removal fields must be ALL NULL (active) or ALL NOT NULL (removed)
    ADD CONSTRAINT chk_vba_removal_parity
        CHECK (
            (removed_at IS NULL AND removal_odometer_km IS NULL AND removal_reason IS NULL)
            OR
            (removed_at IS NOT NULL AND removal_odometer_km IS NOT NULL AND removal_reason IS NOT NULL)
        ),
    -- Prevent overlapping historical or active assignments for the same vehicle
    ADD CONSTRAINT excl_vba_vehicle_no_overlap
        EXCLUDE USING gist (
            vehicle_id WITH =,
            assignment_period WITH &&
        ),
    -- Prevent overlapping historical or active assignments for the same battery pack
    ADD CONSTRAINT excl_vba_battery_no_overlap
        EXCLUDE USING gist (
            battery_id WITH =,
            assignment_period WITH &&
        );

-- ----------------------------------------------------------------------------
-- 9. CHARGING_RECORDS
-- ----------------------------------------------------------------------------
ALTER TABLE charging_records
    ADD CONSTRAINT fk_charging_battery
        FOREIGN KEY (battery_id)
        REFERENCES batteries (battery_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_charging_location
        FOREIGN KEY (location_id)
        REFERENCES locations (location_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_charging_times
        CHECK (session_end_at > session_start_at),
    ADD CONSTRAINT chk_charging_type
        CHECK (charger_type IN ('AC_L1', 'AC_L2', 'DC_FAST')),
    ADD CONSTRAINT chk_charging_start_soc
        CHECK (start_soc_pct BETWEEN 0 AND 100),
    ADD CONSTRAINT chk_charging_end_soc
        CHECK (end_soc_pct BETWEEN start_soc_pct AND 100),
    ADD CONSTRAINT chk_charging_energy
        CHECK (energy_delivered_kwh > 0),
    ADD CONSTRAINT chk_charging_avg_power
        CHECK (avg_power_kw > 0),
    ADD CONSTRAINT chk_charging_max_temp
        CHECK (max_battery_temp_c IS NULL OR max_battery_temp_c BETWEEN -40 AND 90),
    ADD CONSTRAINT chk_charging_ambient_temp
        CHECK (ambient_temp_c IS NULL OR ambient_temp_c BETWEEN -50 AND 60);

-- ----------------------------------------------------------------------------
-- 10. BATTERY_HEALTH_READINGS
-- ----------------------------------------------------------------------------
ALTER TABLE battery_health_readings
    ADD CONSTRAINT fk_bhr_battery
        FOREIGN KEY (battery_id)
        REFERENCES batteries (battery_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_bhr_odometer
        CHECK (odometer_km >= 0),
    ADD CONSTRAINT chk_bhr_soh
        CHECK (soh_pct BETWEEN 0 AND 100),
    ADD CONSTRAINT chk_bhr_capacity
        CHECK (measured_capacity_kwh > 0),
    ADD CONSTRAINT chk_bhr_cycles
        CHECK (cycle_count >= 0),
    ADD CONSTRAINT chk_bhr_resistance
        CHECK (internal_resistance_mohm IS NULL OR internal_resistance_mohm > 0),
    ADD CONSTRAINT chk_bhr_cell_delta
        CHECK (cell_voltage_delta_mv IS NULL OR cell_voltage_delta_mv >= 0),
    ADD CONSTRAINT chk_bhr_source
        CHECK (source_type IN ('bms_periodic', 'service_diagnostic', 'lab_test'));

-- ----------------------------------------------------------------------------
-- 11. SERVICE_RECORDS
-- ----------------------------------------------------------------------------
ALTER TABLE service_records
    -- Target for circular composite FK from vehicle_battery_assignments
    ADD CONSTRAINT uq_service_records_id_vehicle
        UNIQUE (service_record_id, vehicle_id),
    ADD CONSTRAINT fk_service_vehicle
        FOREIGN KEY (vehicle_id)
        REFERENCES vehicles (vehicle_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_service_location
        FOREIGN KEY (location_id)
        REFERENCES locations (location_id)
        ON DELETE RESTRICT,
    -- Composite FK prevents associating a vehicle with an unrelated battery
    ADD CONSTRAINT fk_service_vba_triple
        FOREIGN KEY (assignment_id, vehicle_id, battery_id)
        REFERENCES vehicle_battery_assignments (assignment_id, vehicle_id, battery_id)
        ON DELETE RESTRICT,
    -- Both assignment_id and battery_id must be NULL (non-battery visit) or both NOT NULL
    ADD CONSTRAINT chk_service_battery_pair_nullability
        CHECK ((assignment_id IS NULL) = (battery_id IS NULL)),
    ADD CONSTRAINT chk_service_odometer
        CHECK (odometer_km >= 0),
    ADD CONSTRAINT chk_service_type
        CHECK (service_type IN (
            'routine_inspection', 'diagnostic', 'repair',
            'battery_swap', 'software_update', 'recall'
        )),
    ADD CONSTRAINT chk_service_labor_cost
        CHECK (labor_cost >= 0),
    ADD CONSTRAINT chk_service_parts_cost
        CHECK (parts_cost >= 0);

-- ----------------------------------------------------------------------------
-- 12. WARRANTY_CLAIMS
-- ----------------------------------------------------------------------------
ALTER TABLE warranty_claims
    ADD CONSTRAINT uq_warranty_claims_number UNIQUE (claim_number),
    -- Composite FK guarantees vehicle and battery were genuinely paired
    ADD CONSTRAINT fk_claims_vba_triple
        FOREIGN KEY (assignment_id, vehicle_id, battery_id)
        REFERENCES vehicle_battery_assignments (assignment_id, vehicle_id, battery_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_claims_service_record
        FOREIGN KEY (service_record_id)
        REFERENCES service_records (service_record_id)
        ON DELETE RESTRICT,
    ADD CONSTRAINT chk_claims_dates
        CHECK (resolved_date IS NULL OR resolved_date >= filed_date),
    ADD CONSTRAINT chk_claims_reason
        CHECK (claim_reason IN (
            'soh_below_threshold', 'cell_failure', 'thermal_event',
            'bms_fault', 'connector_defect'
        )),
    ADD CONSTRAINT chk_claims_soh
        CHECK (soh_at_claim_pct IS NULL OR soh_at_claim_pct BETWEEN 0 AND 100),
    ADD CONSTRAINT chk_claims_odometer
        CHECK (odometer_at_claim_km >= 0),
    ADD CONSTRAINT chk_claims_status
        CHECK (claim_status IN ('submitted', 'under_review', 'approved', 'rejected', 'settled')),
    ADD CONSTRAINT chk_claims_claimed_amount
        CHECK (claimed_amount >= 0),
    ADD CONSTRAINT chk_claims_approved_amount
        CHECK (approved_amount IS NULL OR (approved_amount >= 0 AND approved_amount <= claimed_amount)),
    -- Status parity with resolved_date and approved_amount
    ADD CONSTRAINT chk_claims_status_parity
        CHECK (
            (claim_status IN ('submitted', 'under_review') AND resolved_date IS NULL AND approved_amount IS NULL)
            OR (claim_status IN ('approved', 'settled') AND resolved_date IS NOT NULL AND approved_amount IS NOT NULL)
            OR (claim_status = 'rejected' AND resolved_date IS NOT NULL AND (approved_amount IS NULL OR approved_amount = 0))
        ),
    ADD CONSTRAINT chk_claims_post_removal_reason
        CHECK (post_removal_reason IS NULL OR post_removal_reason IN (
            'bench_teardown_pending', 'lab_diagnosis', 'delayed_paperwork'
        )),
    -- State parity: flag and reason must match
    ADD CONSTRAINT chk_claims_post_removal_parity
        CHECK (
            (is_post_removal_claim = FALSE AND post_removal_reason IS NULL)
            OR
            (is_post_removal_claim = TRUE AND post_removal_reason IS NOT NULL)
        );

-- ----------------------------------------------------------------------------
-- 13. DEFERRED CIRCULAR FOREIGN KEY CLOSURE
--     Prevents linking an incoming assignment on Vehicle A to a service record
--     belonging to Vehicle B.
-- ----------------------------------------------------------------------------
ALTER TABLE vehicle_battery_assignments
    ADD CONSTRAINT fk_vba_service_record_vehicle
        FOREIGN KEY (service_record_id, vehicle_id)
        REFERENCES service_records (service_record_id, vehicle_id)
        ON DELETE RESTRICT;