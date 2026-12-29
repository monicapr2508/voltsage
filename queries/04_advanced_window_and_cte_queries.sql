-- =====================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Analytics
-- File: queries/04_advanced_window_and_cte_queries.sql
-- Purpose: Advanced SQL featuring Window Functions (LAG, LEAD, RANK,
--          NTILE, running totals) and multi-CTE analytical pipelines.
-- =====================================================================

-- 1. Sudden SoH Drop Detection Using LAG()
-- Business Question: Which battery health readings showed the sharpest
-- single-interval drop in State of Health compared to the prior reading?
WITH reading_deltas AS (
    SELECT
        b.serial_number,
        bm.chemistry,
        bhr.recorded_at,
        bhr.odometer_km,
        bhr.soh_pct,
        LAG(bhr.soh_pct) OVER (PARTITION BY bhr.battery_id ORDER BY bhr.recorded_at) AS prev_soh_pct,
        LAG(bhr.recorded_at) OVER (PARTITION BY bhr.battery_id ORDER BY bhr.recorded_at) AS prev_recorded_at
    FROM battery_health_readings bhr
    JOIN batteries b ON b.battery_id = bhr.battery_id
    JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
)
SELECT
    serial_number,
    chemistry,
    prev_recorded_at::DATE AS prev_date,
    recorded_at::DATE AS current_date,
    prev_soh_pct,
    soh_pct AS current_soh_pct,
    ROUND(soh_pct - prev_soh_pct, 2) AS soh_change_pct
FROM reading_deltas
WHERE prev_soh_pct IS NOT NULL
ORDER BY soh_change_pct ASC
LIMIT 15;


-- 2. Battery Health Ranking Within Each Chemistry Using RANK()
-- Business Question: Within each battery chemistry (LFP, NMC, NCA), which
-- packs are the top 3 healthiest based on their latest SoH reading?
WITH latest_readings AS (
    SELECT DISTINCT ON (battery_id)
        battery_id,
        soh_pct,
        cycle_count,
        odometer_km
    FROM battery_health_readings
    ORDER BY battery_id, recorded_at DESC
),
ranked_packs AS (
    SELECT
        bm.chemistry,
        bm.model_code,
        b.serial_number,
        lr.soh_pct,
        lr.cycle_count,
        lr.odometer_km,
        RANK() OVER (
            PARTITION BY bm.chemistry
            ORDER BY lr.soh_pct DESC, lr.cycle_count ASC
        ) AS health_rank
    FROM latest_readings lr
    JOIN batteries b ON b.battery_id = lr.battery_id
    JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
)
SELECT *
FROM ranked_packs
WHERE health_rank <= 3
ORDER BY chemistry, health_rank;


-- 3. Cumulative Energy Delivered Over Time by Charger Type (Running Total)
-- Business Question: What is the monthly energy delivery (kWh) and
-- cumulative running total for each charger type across the fleet?
WITH monthly_energy AS (
    SELECT
        DATE_TRUNC('month', session_start_at)::DATE AS month_start,
        charger_type,
        COUNT(*) AS sessions,
        ROUND(SUM(energy_delivered_kwh), 2) AS monthly_kwh
    FROM charging_records
    GROUP BY month_start, charger_type
)
SELECT
    month_start,
    charger_type,
    sessions,
    monthly_kwh,
    ROUND(
        SUM(monthly_kwh) OVER (
            PARTITION BY charger_type
            ORDER BY month_start
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ),
        2
    ) AS cumulative_kwh
FROM monthly_energy
ORDER BY charger_type, month_start;


-- 4. Fleet Risk Quartiles Using NTILE(4)
-- Business Question: How can we segment active battery packs into 4 risk
-- quartiles (Q1 = highest risk, Q4 = healthiest) based on latest SoH?
WITH latest_health AS (
    SELECT DISTINCT ON (battery_id)
        battery_id,
        soh_pct,
        internal_resistance_mohm,
        cell_voltage_delta_mv,
        cycle_count
    FROM battery_health_readings
    ORDER BY battery_id, recorded_at DESC
),
scored AS (
    SELECT
        b.serial_number,
        bm.model_code,
        lh.soh_pct,
        lh.internal_resistance_mohm,
        lh.cell_voltage_delta_mv,
        lh.cycle_count,
        NTILE(4) OVER (ORDER BY lh.soh_pct ASC, lh.internal_resistance_mohm DESC) AS risk_quartile
    FROM latest_health lh
    JOIN batteries b ON b.battery_id = lh.battery_id
    JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
)
SELECT
    risk_quartile,
    COUNT(*) AS pack_count,
    ROUND(MIN(soh_pct), 2) AS min_soh_pct,
    ROUND(AVG(soh_pct), 2) AS avg_soh_pct,
    ROUND(MAX(soh_pct), 2) AS max_soh_pct,
    ROUND(AVG(internal_resistance_mohm), 2) AS avg_resistance_mohm,
    ROUND(AVG(cell_voltage_delta_mv), 2) AS avg_cell_delta_mv
FROM scored
GROUP BY risk_quartile
ORDER BY risk_quartile;


-- 5. Days Between Consecutive Charging Sessions Per Battery Using LEAD()
-- Business Question: What is the average and maximum idle gap (in days)
-- between consecutive charging sessions for each battery pack?
WITH session_gaps AS (
    SELECT
        battery_id,
        session_start_at,
        LEAD(session_start_at) OVER (PARTITION BY battery_id ORDER BY session_start_at) AS next_session_at
    FROM charging_records
)
SELECT
    b.serial_number,
    COUNT(*) AS intervals_measured,
    ROUND(AVG(EXTRACT(EPOCH FROM (next_session_at - session_start_at)) / 86400.0), 1) AS avg_days_between_charges,
    ROUND(MAX(EXTRACT(EPOCH FROM (next_session_at - session_start_at)) / 86400.0), 1) AS max_idle_days
FROM session_gaps sg
JOIN batteries b ON b.battery_id = sg.battery_id
WHERE next_session_at IS NOT NULL
GROUP BY b.serial_number
ORDER BY max_idle_days DESC
LIMIT 15;


-- 6. 3-Reading Moving Average SoH Trend per Battery Pack
-- Business Question: Smooth out sensor noise by calculating a rolling
-- 3-reading moving average of SoH for each battery pack over time.
SELECT
    b.serial_number,
    bhr.recorded_at::DATE AS reading_date,
    bhr.soh_pct,
    ROUND(
        AVG(bhr.soh_pct) OVER (
            PARTITION BY bhr.battery_id
            ORDER BY bhr.recorded_at
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ),
        2
    ) AS rolling_3_avg_soh_pct
FROM battery_health_readings bhr
JOIN batteries b ON b.battery_id = bhr.battery_id
ORDER BY b.serial_number, bhr.recorded_at
LIMIT 30;


-- 7. Top 5 High-Risk Vehicles Composite Scorecard (Multi-CTE)
-- Business Question: Which vehicles combine low SoH, heavy DC fast charging,
-- high operating temperatures, and existing warranty/service history?
WITH latest_soh AS (
    SELECT DISTINCT ON (battery_id)
        battery_id,
        soh_pct,
        cycle_count
    FROM battery_health_readings
    ORDER BY battery_id, recorded_at DESC
),
charge_stats AS (
    SELECT
        battery_id,
        ROUND(COUNT(*) FILTER (WHERE charger_type = 'DC_FAST') * 100.0 / NULLIF(COUNT(*), 0), 1) AS dc_fast_pct,
        ROUND(AVG(max_battery_temp_c), 1) AS avg_max_temp_c
    FROM charging_records
    GROUP BY battery_id
),
claim_stats AS (
    SELECT
        battery_id,
        COUNT(*) AS claim_count
    FROM warranty_claims
    GROUP BY battery_id
)
SELECT
    v.vin,
    b.serial_number,
    bm.model_code,
    l.climate_zone,
    ls.soh_pct,
    COALESCE(cs.dc_fast_pct, 0) AS dc_fast_pct,
    COALESCE(cs.avg_max_temp_c, 0) AS avg_max_temp_c,
    COALESCE(cl.claim_count, 0) AS warranty_claims,
    ROUND(
        (100 - ls.soh_pct) * 2.0
        + COALESCE(cs.dc_fast_pct, 0) * 0.3
        + COALESCE(cl.claim_count, 0) * 15.0,
        2
    ) AS composite_risk_score
FROM vehicles v
JOIN locations l ON l.location_id = v.home_location_id
JOIN vehicle_battery_assignments vba ON vba.vehicle_id = v.vehicle_id AND vba.removed_at IS NULL
JOIN batteries b ON b.battery_id = vba.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
JOIN latest_soh ls ON ls.battery_id = b.battery_id
LEFT JOIN charge_stats cs ON cs.battery_id = b.battery_id
LEFT JOIN claim_stats cl ON cl.battery_id = b.battery_id
ORDER BY composite_risk_score DESC
LIMIT 10;


-- 8. Executive KPI Summary (Single-Row Dashboard Query)
-- Business Question: Give leadership a single-row snapshot of the entire
-- VoltSage fleet, battery health, charging volume, and warranty pipeline.
SELECT
    (SELECT COUNT(*) FROM vehicles) AS total_vehicles,
    (SELECT COUNT(*) FROM batteries) AS total_battery_packs,
    (SELECT COUNT(*) FROM charging_records) AS total_charging_sessions,
    (SELECT ROUND(SUM(energy_delivered_kwh), 2) FROM charging_records) AS total_energy_delivered_kwh,
    (SELECT ROUND(AVG(soh_pct), 2) FROM battery_health_readings) AS fleet_avg_soh_pct,
    (SELECT COUNT(*) FROM service_records) AS total_service_visits,
    (SELECT COUNT(*) FROM warranty_claims) AS total_warranty_claims,
    (SELECT COUNT(*) FROM warranty_claims WHERE claim_status IN ('approved', 'settled')) AS approved_or_settled_claims;
    