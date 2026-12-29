BEGIN;

-- 1. LOCATIONS (12 global sites)
INSERT INTO locations (location_name, location_type, city, state_province, country, postal_code, latitude, longitude, climate_zone) VALUES
('VoltSage Service Austin',    'service_center', 'Austin',    'TX', 'USA',     '78701',  30.267200, -97.743100, 'arid_hot'),
('VoltSage Hub Phoenix',       'charging_hub',   'Phoenix',   'AZ', 'USA',     '85004',  33.448400, -112.074000, 'arid_hot'),
('VoltSage Center Seattle',    'service_center', 'Seattle',   'WA', 'USA',     '98101',  47.606200, -122.332100, 'temperate'),
('VoltSage Depot Chicago',     'depot',          'Chicago',   'IL', 'USA',     '60601',  41.878100, -87.629800, 'cold'),
('VoltSage Dealer Denver',     'dealership',     'Denver',    'CO', 'USA',     '80202',  39.739200, -104.990300, 'cold'),
('VoltSage Service Munich',    'service_center', 'Munich',    'BY', 'Germany', '80331',  48.135100,  11.582000, 'temperate'),
('VoltSage Hub Berlin',        'charging_hub',   'Berlin',    'BE', 'Germany', '10115',  52.520000,  13.405000, 'temperate'),
('VoltSage Center Oslo',       'service_center', 'Oslo',      'OS', 'Norway',  '0150',   59.913900,  10.752200, 'cold'),
('VoltSage Service Bengaluru', 'service_center', 'Bengaluru', 'KA', 'India',   '560001', 12.971600,  77.594600, 'tropical_hot'),
('VoltSage Hub Chennai',       'charging_hub',   'Chennai',   'TN', 'India',   '600001', 13.082700,  80.270700, 'tropical_hot'),
('VoltSage Service London',    'service_center', 'London',    'GL', 'UK',      'EC1A',   51.507200,  -0.127600, 'temperate'),
('VoltSage Depot Toronto',     'depot',          'Toronto',   'ON', 'Canada',  'M5H',    43.653200, -79.383200, 'cold');

-- 2. BATTERY MODELS (4 specs)
INSERT INTO battery_models (model_code, manufacturer, chemistry, nominal_capacity_kwh, nominal_voltage_v, max_charge_rate_kw, warranty_years, warranty_km, warranty_soh_threshold_pct) VALUES
('BM-LFP-60-V1',  'CellCore Energy', 'LFP',  60.00, 400.0, 170.0, 8, 160000, 70.00),
('BM-NMC-75-V1',  'NordVolt GmbH',   'NMC',  75.00, 400.0, 210.0, 8, 160000, 70.00),
('BM-NCA-90-V2',  'ApexCell Corp',   'NCA',  90.00, 800.0, 250.0, 8, 180000, 72.00),
('BM-NMC-100-V2', 'NordVolt GmbH',   'NMC', 100.00, 800.0, 270.0, 8, 200000, 70.00);

-- 3. VEHICLE MODELS (6 models)
INSERT INTO vehicle_models (make, model_name, trim_level, model_year, body_type) VALUES
('VoltMotors', 'AeroS',  'Standard RWD',    2022, 'Sedan'),
('VoltMotors', 'AeroS',  'Long Range AWD',  2023, 'Sedan'),
('VoltMotors', 'TerraX', 'Base SUV',        2022, 'SUV'),
('VoltMotors', 'TerraX', 'Performance AWD', 2023, 'SUV'),
('VoltMotors', 'CargoV', 'Fleet Van',       2022, 'Van'),
('VoltMotors', 'LuxE',   'Grand Touring',   2024, 'Sedan');

-- 4. VEHICLE-BATTERY COMPATIBILITY (1 default per vehicle model)
INSERT INTO vehicle_battery_compatibility (vehicle_model_id, battery_model_id, is_default, compatibility_status, effective_from, effective_to)
SELECT vm.vehicle_model_id, bm.battery_model_id, TRUE, 'approved', DATE '2020-01-01', NULL
FROM vehicle_models vm
JOIN battery_models bm ON (
    (vm.model_name = 'AeroS'  AND vm.trim_level = 'Standard RWD'    AND bm.model_code = 'BM-LFP-60-V1') OR
    (vm.model_name = 'AeroS'  AND vm.trim_level = 'Long Range AWD'  AND bm.model_code = 'BM-NMC-75-V1') OR
    (vm.model_name = 'TerraX' AND vm.trim_level = 'Base SUV'        AND bm.model_code = 'BM-NMC-75-V1') OR
    (vm.model_name = 'TerraX' AND vm.trim_level = 'Performance AWD' AND bm.model_code = 'BM-NCA-90-V2') OR
    (vm.model_name = 'CargoV' AND vm.trim_level = 'Fleet Van'       AND bm.model_code = 'BM-LFP-60-V1') OR
    (vm.model_name = 'LuxE'   AND vm.trim_level = 'Grand Touring'   AND bm.model_code = 'BM-NMC-100-V2')
);

-- Approved optional replacement/upgrade compatibility
INSERT INTO vehicle_battery_compatibility (vehicle_model_id, battery_model_id, is_default, compatibility_status, effective_from, effective_to)
SELECT vm.vehicle_model_id, bm.battery_model_id, FALSE, 'approved', DATE '2021-01-01', NULL
FROM vehicle_models vm
JOIN battery_models bm ON (
    (vm.model_name = 'AeroS'  AND vm.trim_level = 'Standard RWD'    AND bm.model_code = 'BM-NMC-75-V1') OR
    (vm.model_name = 'AeroS'  AND vm.trim_level = 'Long Range AWD'  AND bm.model_code = 'BM-NCA-90-V2') OR
    (vm.model_name = 'TerraX' AND vm.trim_level = 'Performance AWD' AND bm.model_code = 'BM-NMC-100-V2')
);

-- 5. CUSTOMERS (65 customers)
INSERT INTO customers (customer_type, full_name_or_org, email, primary_location_id)
SELECT
    CASE WHEN i % 5 = 0 THEN 'fleet' WHEN i % 7 = 0 THEN 'lease' ELSE 'individual' END,
    CASE WHEN i % 5 = 0 THEN 'EcoFleet Mobility #' || i ELSE 'Customer Owner #' || i END,
    'customer' || LPAD(i::TEXT, 3, '0') || '@voltsage-demo.local',
    ((i - 1) % 12) + 1
FROM generate_series(1, 65) AS i;

-- 6. VEHICLES (100 vehicles)
INSERT INTO vehicles (vin, vehicle_model_id, customer_id, home_location_id, manufacturing_date, delivery_date, vehicle_status)
SELECT
    '1VS' || LPAD(i::TEXT, 6, '0') || 'A' || LPAD((i * 7 % 9999999)::TEXT, 7, '0'),
    ((i - 1) % 6) + 1,
    ((i - 1) % 65) + 1,
    ((i - 1) % 12) + 1,
    DATE '2022-01-01' + ((i * 7) % 850),
    DATE '2022-01-25' + ((i * 7) % 850),
    'active'
FROM generate_series(1, 100) AS i;

-- 7. BATTERIES (100 factory-original packs)
INSERT INTO batteries (serial_number, battery_model_id, manufacturing_date, manufacturing_plant, battery_status)
SELECT
    'VS-PK-' || LPAD(v.vehicle_id::TEXT, 5, '0') || '-A',
    vbc.battery_model_id,
    v.manufacturing_date - 10,
    (ARRAY['Gigafactory Nevada','Berlin Pack Plant','Chennai Cell Hub','Oslo Assembly'])[((v.vehicle_id - 1) % 4) + 1],
    'installed'
FROM vehicles v
JOIN vehicle_battery_compatibility vbc
    ON vbc.vehicle_model_id = v.vehicle_model_id AND vbc.is_default = TRUE
ORDER BY v.vehicle_id;

-- 8. VEHICLE_BATTERY_ASSIGNMENTS (100 factory-original links)
INSERT INTO vehicle_battery_assignments (
    vehicle_id, battery_id, installed_at, removed_at,
    install_odometer_km, removal_odometer_km,
    assignment_reason, removal_reason, service_record_id
)
SELECT
    v.vehicle_id,
    b.battery_id,
    (v.delivery_date::TEXT || ' 09:00:00+00')::TIMESTAMPTZ,
    NULL,
    0,
    NULL,
    'factory_original',
    NULL,
    NULL
FROM vehicles v
JOIN batteries b ON b.serial_number = 'VS-PK-' || LPAD(v.vehicle_id::TEXT, 5, '0') || '-A'
ORDER BY v.vehicle_id;

-- 9. CHARGING_RECORDS (1,000 sessions)
INSERT INTO charging_records (
    battery_id, location_id, session_start_at, session_end_at,
    charger_type, start_soc_pct, end_soc_pct, energy_delivered_kwh,
    avg_power_kw, max_battery_temp_c, ambient_temp_c
)
SELECT
    a.battery_id,
    CASE WHEN (i % 4 = 0) THEN NULL ELSE ((i - 1) % 12) + 1 END,
    a.installed_at + ((i % 400) || ' days')::INTERVAL + ((i % 12) || ' hours')::INTERVAL,
    a.installed_at + ((i % 400) || ' days')::INTERVAL + ((i % 12) || ' hours')::INTERVAL
        + (CASE WHEN i % 3 = 0 THEN '40 minutes' ELSE '150 minutes' END)::INTERVAL,
    CASE WHEN i % 10 = 0 THEN 'AC_L1' WHEN i % 3 = 0 THEN 'DC_FAST' ELSE 'AC_L2' END,
    ROUND((15 + (i % 30))::NUMERIC, 2),
    ROUND((65 + (i % 30))::NUMERIC, 2),
    ROUND((bm.nominal_capacity_kwh * 0.50)::NUMERIC, 3),
    CASE WHEN i % 3 = 0 THEN 120.00 WHEN i % 10 = 0 THEN 1.80 ELSE 11.00 END,
    CASE WHEN i % 3 = 0 THEN 42.50 ELSE 28.00 END,
    ROUND((12 + (i % 24))::NUMERIC, 2)
FROM generate_series(1, 1000) AS i
JOIN vehicle_battery_assignments a ON a.assignment_id = ((i - 1) % 100) + 1
JOIN batteries b ON b.battery_id = a.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id;

-- 10. BATTERY_HEALTH_READINGS (500 snapshots)
INSERT INTO battery_health_readings (
    battery_id, recorded_at, odometer_km, soh_pct, measured_capacity_kwh,
    cycle_count, internal_resistance_mohm, cell_voltage_delta_mv,
    avg_operating_temp_c, source_type
)
SELECT
    a.battery_id,
    a.installed_at + ((i % 450) || ' days')::INTERVAL,
    5000 + (i * 220) % 120000,
    ROUND((99.0 - ((i * 7) % 32))::NUMERIC, 2),
    ROUND((bm.nominal_capacity_kwh * ((99.0 - ((i * 7) % 32)) / 100.0))::NUMERIC, 2),
    20 + (i * 3) % 450,
    ROUND((25.0 + ((i * 7) % 32) * 1.1)::NUMERIC, 3),
    ROUND((8.0 + ((i * 7) % 32) * 1.5)::NUMERIC, 2),
    ROUND((15 + (i % 22))::NUMERIC, 2),
    (ARRAY['bms_periodic','service_diagnostic','lab_test'])[((i - 1) % 3) + 1]
FROM generate_series(1, 500) AS i
JOIN vehicle_battery_assignments a ON a.assignment_id = ((i - 1) % 100) + 1
JOIN batteries b ON b.battery_id = a.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id;

-- 11. SERVICE_RECORDS (100 visits)
INSERT INTO service_records (
    vehicle_id, assignment_id, battery_id, location_id, service_date,
    odometer_km, service_type, fault_code, labor_cost, parts_cost,
    currency_code, technician_notes
)
SELECT
    a.vehicle_id,
    CASE WHEN i % 5 = 0 THEN NULL ELSE a.assignment_id END,
    CASE WHEN i % 5 = 0 THEN NULL ELSE a.battery_id END,
    ((i - 1) % 12) + 1,
    (a.installed_at AT TIME ZONE 'UTC')::DATE + (10 + (i % 180)),
    8000 + (i * 1100) % 110000,
    (ARRAY['routine_inspection','diagnostic','repair','software_update','recall'])[((i - 1) % 5) + 1],
    CASE WHEN i % 2 = 0 THEN 'BMS-P0A80' ELSE NULL END,
    ROUND((120 + (i * 15) % 350)::NUMERIC, 2),
    ROUND((50 + (i * 40) % 600)::NUMERIC, 2),
    (ARRAY['USD','EUR','NOK','INR','GBP','CAD'])[((i - 1) % 6) + 1]::iso_4217_currency,
    'Scheduled VoltSage maintenance visit #' || i
FROM generate_series(1, 100) AS i
JOIN vehicle_battery_assignments a ON a.assignment_id = i;

-- 12. WARRANTY_CLAIMS (50 claims)
INSERT INTO warranty_claims (
    claim_number, assignment_id, vehicle_id, battery_id, service_record_id,
    filed_date, resolved_date, claim_reason, soh_at_claim_pct,
    odometer_at_claim_km, claim_status, claimed_amount, approved_amount,
    currency_code, is_post_removal_claim, post_removal_reason
)
SELECT
    'WC-2026-' || LPAD(i::TEXT, 4, '0'),
    a.assignment_id,
    a.vehicle_id,
    a.battery_id,
    sr.service_record_id,
    (a.installed_at AT TIME ZONE 'UTC')::DATE + (60 + (i % 180)),
    CASE WHEN i % 5 IN (1, 2, 3) THEN (a.installed_at AT TIME ZONE 'UTC')::DATE + (85 + (i % 180)) ELSE NULL END,
    (ARRAY['soh_below_threshold','cell_failure','thermal_event','bms_fault','connector_defect'])[((i - 1) % 5) + 1],
    ROUND((64.0 + (i % 20))::NUMERIC, 2),
    25000 + (i * 1800),
    CASE WHEN i % 5 = 1 THEN 'approved' WHEN i % 5 = 2 THEN 'settled' WHEN i % 5 = 3 THEN 'rejected' WHEN i % 5 = 4 THEN 'under_review' ELSE 'submitted' END,
    ROUND((2000 + (i * 150))::NUMERIC, 2),
    CASE WHEN i % 5 IN (1, 2) THEN ROUND((1800 + (i * 120))::NUMERIC, 2) WHEN i % 5 = 3 THEN 0.00 ELSE NULL END,
    (ARRAY['USD','EUR','NOK','INR','GBP','CAD'])[((i - 1) % 6) + 1]::iso_4217_currency,
    FALSE,
    NULL
FROM generate_series(1, 50) AS i
JOIN vehicle_battery_assignments a ON a.assignment_id = i
JOIN service_records sr ON sr.service_record_id = i;

COMMIT;