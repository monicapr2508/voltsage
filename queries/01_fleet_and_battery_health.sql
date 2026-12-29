-- =====================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Analytics
-- File: queries/01_fleet_and_battery_health.sql
-- Purpose: Fleet composition, State of Health (SoH) trends,
--          degradation by chemistry, and end-of-warranty risk.
-- =====================================================================

-- 1. Fleet Overview by Vehicle Model and Customer Type
-- Business Question: How is our active EV fleet distributed across
-- vehicle models and customer segments (individual, fleet, lease)?
SELECT
    vm.make,
    vm.model_name,
    vm.trim_level,
    c.customer_type,
    COUNT(v.vehicle_id) AS total_vehicles
FROM vehicles v
JOIN vehicle_models vm ON vm.vehicle_model_id = v.vehicle_model_id
JOIN customers c ON c.customer_id = v.customer_id
GROUP BY vm.make, vm.model_name, vm.trim_level, c.customer_type
ORDER BY vm.model_name, vm.trim_level, total_vehicles DESC;


-- 2. Average Battery Health (SoH) and Cycle Count by Chemistry
-- Business Question: Which battery chemistry (LFP, NMC, NCA) is holding
-- up best across the fleet based on average SoH, internal resistance, and cycles?
SELECT
    bm.chemistry,
    COUNT(DISTINCT b.battery_id) AS total_packs,
    COUNT(*) AS total_readings,
    ROUND(AVG(bhr.soh_pct), 2) AS avg_soh_pct,
    ROUND(MIN(bhr.soh_pct), 2) AS min_soh_pct,
    ROUND(MAX(bhr.soh_pct), 2) AS max_soh_pct,
    ROUND(AVG(bhr.cycle_count), 0) AS avg_cycles,
    ROUND(AVG(bhr.internal_resistance_mohm), 2) AS avg_resistance_mohm
FROM battery_health_readings bhr
JOIN batteries b ON b.battery_id = bhr.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
GROUP BY bm.chemistry
ORDER BY avg_soh_pct DESC;


-- 3. Latest SoH Snapshot per Battery Pack
-- Business Question: What is the most recent health reading for every
-- battery pack currently installed in a vehicle?
SELECT DISTINCT ON (b.battery_id)
    b.battery_id,
    b.serial_number,
    bm.model_code,
    bm.chemistry,
    bhr.recorded_at,
    bhr.odometer_km,
    bhr.soh_pct,
    bhr.cycle_count,
    bhr.cell_voltage_delta_mv
FROM batteries b
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
JOIN battery_health_readings bhr ON bhr.battery_id = b.battery_id
ORDER BY b.battery_id, bhr.recorded_at DESC;


-- 4. Batteries At or Below Warranty SoH Threshold
-- Business Question: Which battery packs have already dipped below
-- their model's warranty SoH threshold and may trigger a warranty claim?
WITH latest_health AS (
    SELECT DISTINCT ON (battery_id)
        battery_id,
        recorded_at,
        odometer_km,
        soh_pct,
        cycle_count
    FROM battery_health_readings
    ORDER BY battery_id, recorded_at DESC
)
SELECT
    v.vin,
    b.serial_number,
    bm.model_code,
    bm.chemistry,
    lh.odometer_km,
    bm.warranty_km,
    lh.soh_pct AS current_soh_pct,
    bm.warranty_soh_threshold_pct AS threshold_pct,
    ROUND(bm.warranty_soh_threshold_pct - lh.soh_pct, 2) AS pct_below_threshold
FROM latest_health lh
JOIN batteries b ON b.battery_id = lh.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
JOIN vehicle_battery_assignments vba ON vba.battery_id = b.battery_id AND vba.removed_at IS NULL
JOIN vehicles v ON v.vehicle_id = vba.vehicle_id
WHERE lh.soh_pct <= bm.warranty_soh_threshold_pct
ORDER BY pct_below_threshold DESC;


-- 5. SoH Degradation by Cycle Count Bucket
-- Business Question: How fast does average State of Health drop as
-- battery packs accumulate charge cycles?
SELECT
    CASE
        WHEN cycle_count < 100 THEN '01: 0 - 99 cycles'
        WHEN cycle_count < 200 THEN '02: 100 - 199 cycles'
        WHEN cycle_count < 300 THEN '03: 200 - 299 cycles'
        WHEN cycle_count < 400 THEN '04: 300 - 399 cycles'
        ELSE '05: 400+ cycles'
    END AS cycle_bucket,
    COUNT(*) AS reading_count,
    ROUND(AVG(soh_pct), 2) AS avg_soh_pct,
    ROUND(AVG(internal_resistance_mohm), 2) AS avg_resistance_mohm,
    ROUND(AVG(cell_voltage_delta_mv), 2) AS avg_voltage_delta_mv
FROM battery_health_readings
GROUP BY cycle_bucket
ORDER BY cycle_bucket;


-- 6. Manufacturing Plant Quality Comparison
-- Business Question: Do battery packs built at certain plants show
-- lower average SoH or higher cell voltage imbalance?
SELECT
    b.manufacturing_plant,
    COUNT(DISTINCT b.battery_id) AS packs_produced,
    ROUND(AVG(bhr.soh_pct), 2) AS avg_soh_pct,
    ROUND(AVG(bhr.internal_resistance_mohm), 2) AS avg_resistance_mohm,
    ROUND(AVG(bhr.cell_voltage_delta_mv), 2) AS avg_cell_delta_mv
FROM batteries b
JOIN battery_health_readings bhr ON bhr.battery_id = b.battery_id
GROUP BY b.manufacturing_plant
ORDER BY avg_soh_pct DESC;


-- 7. Capacity Loss (kWh) vs. Nominal Capacity by Battery Model
-- Business Question: On average, how many kWh of usable capacity have
-- our battery models lost compared to their factory-rated capacity?
SELECT
    bm.model_code,
    bm.chemistry,
    bm.nominal_capacity_kwh,
    ROUND(AVG(bhr.measured_capacity_kwh), 2) AS avg_measured_kwh,
    ROUND(AVG(bm.nominal_capacity_kwh - bhr.measured_capacity_kwh), 2) AS avg_capacity_lost_kwh,
    ROUND(
        AVG((bm.nominal_capacity_kwh - bhr.measured_capacity_kwh) / bm.nominal_capacity_kwh) * 100,
        2
    ) AS avg_capacity_loss_pct
FROM battery_health_readings bhr
JOIN batteries b ON b.battery_id = bhr.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
GROUP BY bm.model_code, bm.chemistry, bm.nominal_capacity_kwh
ORDER BY avg_capacity_loss_pct DESC;


-- 8. Active Fleet Capacity by Geographic Climate Zone
-- Business Question: Where are our vehicles concentrated by climate zone,
-- and what is the total nominal battery capacity deployed in each region?
SELECT
    l.climate_zone,
    COUNT(DISTINCT v.vehicle_id) AS active_vehicles,
    ROUND(SUM(bm.nominal_capacity_kwh), 2) AS total_deployed_kwh,
    ROUND(AVG(bm.nominal_capacity_kwh), 2) AS avg_pack_size_kwh
FROM vehicles v
JOIN locations l ON l.location_id = v.home_location_id
JOIN vehicle_battery_assignments vba ON vba.vehicle_id = v.vehicle_id AND vba.removed_at IS NULL
JOIN batteries b ON b.battery_id = vba.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
GROUP BY l.climate_zone
ORDER BY total_deployed_kwh DESC;