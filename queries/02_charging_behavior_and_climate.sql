
-- =====================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Analytics
-- File: queries/02_charging_behavior_and_climate.sql
-- Purpose: Charging behavior analysis, DC fast-charge impact,
--          thermal stress, and regional climate comparisons.
-- =====================================================================

-- 1. Charging Sessions Breakdown by Charger Type
-- Business Question: How are charging sessions distributed across AC_L1,
-- AC_L2, and DC_FAST chargers, and how do energy and temperature compare?
SELECT
    charger_type,
    COUNT(*) AS total_sessions,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS share_pct,
    ROUND(AVG(energy_delivered_kwh), 2) AS avg_energy_kwh,
    ROUND(AVG(avg_power_kw), 2) AS avg_power_kw,
    ROUND(AVG(max_battery_temp_c), 2) AS avg_max_battery_temp_c,
    ROUND(AVG(EXTRACT(EPOCH FROM (session_end_at - session_start_at)) / 60.0), 1) AS avg_duration_mins
FROM charging_records
GROUP BY charger_type
ORDER BY total_sessions DESC;


-- 2. DC Fast-Charge Ratio vs. Latest Battery Health (SoH)
-- Business Question: Do battery packs that rely more heavily on DC fast
-- charging show lower State of Health compared to AC-dominant packs?
WITH charging_mix AS (
    SELECT
        battery_id,
        COUNT(*) AS total_sessions,
        COUNT(*) FILTER (WHERE charger_type = 'DC_FAST') AS dc_fast_sessions,
        ROUND(
            COUNT(*) FILTER (WHERE charger_type = 'DC_FAST') * 100.0 / NULLIF(COUNT(*), 0),
            2
        ) AS dc_fast_pct,
        ROUND(AVG(max_battery_temp_c), 2) AS avg_max_temp_c
    FROM charging_records
    GROUP BY battery_id
),
latest_soh AS (
    SELECT DISTINCT ON (battery_id)
        battery_id,
        soh_pct,
        cycle_count
    FROM battery_health_readings
    ORDER BY battery_id, recorded_at DESC
)
SELECT
    CASE
        WHEN cm.dc_fast_pct >= 50 THEN 'High DC Fast (>=50%)'
        WHEN cm.dc_fast_pct >= 25 THEN 'Moderate DC Fast (25-49%)'
        ELSE 'AC Dominant (<25% DC)'
    END AS charging_profile,
    COUNT(*) AS battery_count,
    ROUND(AVG(cm.dc_fast_pct), 2) AS avg_dc_fast_pct,
    ROUND(AVG(cm.avg_max_temp_c), 2) AS avg_max_temp_c,
    ROUND(AVG(ls.soh_pct), 2) AS avg_latest_soh_pct,
    ROUND(AVG(ls.cycle_count), 0) AS avg_cycles
FROM charging_mix cm
JOIN latest_soh ls ON ls.battery_id = cm.battery_id
GROUP BY charging_profile
ORDER BY avg_latest_soh_pct DESC;


-- 3. Thermal Stress by Climate Zone
-- Business Question: Which climate zones experience the highest ambient
-- and peak battery temperatures during charging sessions?
SELECT
    l.climate_zone,
    COUNT(*) AS total_sessions,
    ROUND(AVG(cr.ambient_temp_c), 2) AS avg_ambient_temp_c,
    ROUND(AVG(cr.max_battery_temp_c), 2) AS avg_max_battery_temp_c,
    ROUND(MAX(cr.max_battery_temp_c), 2) AS peak_battery_temp_c,
    ROUND(AVG(cr.max_battery_temp_c - cr.ambient_temp_c), 2) AS avg_temp_rise_c
FROM charging_records cr
JOIN locations l ON l.location_id = cr.location_id
GROUP BY l.climate_zone
ORDER BY avg_max_battery_temp_c DESC;


-- 4. High-Temperature Charging Events (>= 40 C) by Battery Chemistry
-- Business Question: Which battery chemistries are most frequently exposed
-- to high peak temperatures (>= 40 C) during charging?
SELECT
    bm.chemistry,
    COUNT(*) AS total_sessions,
    COUNT(*) FILTER (WHERE cr.max_battery_temp_c >= 40.0) AS hot_sessions,
    ROUND(
        COUNT(*) FILTER (WHERE cr.max_battery_temp_c >= 40.0) * 100.0
        / NULLIF(COUNT(*), 0),
        2
    ) AS hot_session_pct,
    ROUND(AVG(cr.max_battery_temp_c), 2) AS avg_max_temp_c
FROM charging_records cr
JOIN batteries b ON b.battery_id = cr.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
GROUP BY bm.chemistry
ORDER BY hot_session_pct DESC;


-- 5. State of Charge (SoC) Window Habits by Charger Type
-- Business Question: What are the typical starting SoC, ending SoC,
-- and SoC gain per session for each charger type?
SELECT
    charger_type,
    ROUND(AVG(start_soc_pct), 2) AS avg_start_soc_pct,
    ROUND(AVG(end_soc_pct), 2) AS avg_end_soc_pct,
    ROUND(AVG(end_soc_pct - start_soc_pct), 2) AS avg_soc_added_pct,
    COUNT(*) FILTER (WHERE end_soc_pct >= 90.0) AS sessions_charged_above_90_pct
FROM charging_records
GROUP BY charger_type
ORDER BY avg_soc_added_pct DESC;


-- 6. Top 10 Busiest Charging Locations by Energy Delivered
-- Business Question: Which hubs/depots deliver the most total energy (kWh)?
SELECT
    l.location_name,
    l.city,
    l.country,
    l.climate_zone,
    COUNT(*) AS total_sessions,
    ROUND(SUM(cr.energy_delivered_kwh), 2) AS total_energy_kwh,
    ROUND(AVG(cr.avg_power_kw), 2) AS avg_power_kw
FROM charging_records cr
JOIN locations l ON l.location_id = cr.location_id
GROUP BY l.location_id, l.location_name, l.city, l.country, l.climate_zone
ORDER BY total_energy_kwh DESC
LIMIT 10;


-- 7. Battery Health (SoH) Comparison Across Climate Zones
-- Business Question: Does a vehicle's home climate zone correlate with
-- differences in average battery health and cell voltage imbalance?
SELECT
    l.climate_zone,
    COUNT(DISTINCT v.vehicle_id) AS vehicles_in_zone,
    ROUND(AVG(bhr.soh_pct), 2) AS avg_soh_pct,
    ROUND(AVG(bhr.internal_resistance_mohm), 2) AS avg_resistance_mohm,
    ROUND(AVG(bhr.cell_voltage_delta_mv), 2) AS avg_cell_delta_mv,
    ROUND(AVG(bhr.avg_operating_temp_c), 2) AS avg_operating_temp_c
FROM vehicles v
JOIN locations l ON l.location_id = v.home_location_id
JOIN vehicle_battery_assignments vba ON vba.vehicle_id = v.vehicle_id AND vba.removed_at IS NULL
JOIN battery_health_readings bhr ON bhr.battery_id = vba.battery_id
GROUP BY l.climate_zone
ORDER BY avg_soh_pct DESC;


-- 8. Unlocated (Public / Roaming) vs. Network Charging Sessions
-- Business Question: How much charging happens off-network (NULL location)
-- compared to known VoltSage locations?
SELECT
    CASE WHEN location_id IS NULL THEN 'Off-Network / Roaming' ELSE 'VoltSage Network' END AS network_type,
    COUNT(*) AS total_sessions,
    ROUND(SUM(energy_delivered_kwh), 2) AS total_energy_kwh,
    ROUND(AVG(avg_power_kw), 2) AS avg_power_kw,
    ROUND(COUNT(*) FILTER (WHERE charger_type = 'DC_FAST') * 100.0 / COUNT(*), 2) AS dc_fast_share_pct
FROM charging_records
GROUP BY network_type
ORDER BY total_sessions DESC;
