-- =====================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Analytics
-- File: queries/03_service_and_warranty_analytics.sql
-- Purpose: Warranty claim approval rates, financial exposure,
--          resolution turnaround times, and service center analytics.
-- =====================================================================

-- 1. Warranty Claim Status Distribution & Financial Totals
-- Business Question: How many warranty claims are in each status, and
-- what is the total claimed vs. approved amount?
SELECT
    claim_status,
    COUNT(*) AS total_claims,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS share_pct,
    ROUND(SUM(claimed_amount), 2) AS total_claimed_amount,
    ROUND(COALESCE(SUM(approved_amount), 0), 2) AS total_approved_amount,
    ROUND(AVG(soh_at_claim_pct), 2) AS avg_soh_at_claim_pct
FROM warranty_claims
GROUP BY claim_status
ORDER BY total_claims DESC;


-- 2. Warranty Approval Rate & Average Turnaround Time by Claim Reason
-- Business Question: Which failure reasons have the highest approval rates,
-- and how many days does it take to resolve each type of claim?
SELECT
    claim_reason,
    COUNT(*) AS total_claims,
    COUNT(*) FILTER (WHERE claim_status IN ('approved', 'settled')) AS approved_claims,
    COUNT(*) FILTER (WHERE claim_status = 'rejected') AS rejected_claims,
    ROUND(
        COUNT(*) FILTER (WHERE claim_status IN ('approved', 'settled')) * 100.0
        / NULLIF(COUNT(*) FILTER (WHERE claim_status IN ('approved', 'settled', 'rejected')), 0),
        2
    ) AS approval_rate_pct,
    ROUND(AVG(resolved_date - filed_date) FILTER (WHERE resolved_date IS NOT NULL), 1) AS avg_days_to_resolve,
    ROUND(AVG(claimed_amount), 2) AS avg_claimed_amount
FROM warranty_claims
GROUP BY claim_reason
ORDER BY total_claims DESC;


-- 3. Warranty Exposure by Battery Chemistry & Model
-- Business Question: Which battery models generate the most warranty claims
-- and the highest average claimed/approved payouts?
SELECT
    bm.model_code,
    bm.chemistry,
    COUNT(wc.claim_id) AS total_claims,
    ROUND(AVG(wc.soh_at_claim_pct), 2) AS avg_soh_at_claim_pct,
    ROUND(AVG(wc.odometer_at_claim_km), 0) AS avg_odometer_km,
    ROUND(SUM(wc.claimed_amount), 2) AS total_claimed,
    ROUND(COALESCE(SUM(wc.approved_amount), 0), 2) AS total_approved
FROM warranty_claims wc
JOIN batteries b ON b.battery_id = wc.battery_id
JOIN battery_models bm ON bm.battery_model_id = b.battery_model_id
GROUP BY bm.model_code, bm.chemistry
ORDER BY total_claims DESC, total_claimed DESC;


-- 4. Multi-Currency Warranty Payout Summary
-- Business Question: What is our warranty payout breakdown grouped by
-- ISO 4217 currency code (avoiding invalid cross-currency sums)?
SELECT
    currency_code,
    COUNT(*) AS total_claims,
    ROUND(SUM(claimed_amount), 2) AS total_claimed,
    ROUND(COALESCE(SUM(approved_amount), 0), 2) AS total_approved,
    ROUND(
        COALESCE(SUM(approved_amount), 0) * 100.0 / NULLIF(SUM(claimed_amount), 0),
        2
    ) AS approved_to_claimed_pct
FROM warranty_claims
GROUP BY currency_code
ORDER BY total_claims DESC;


-- 5. Service Records Breakdown by Service Type
-- Business Question: What kinds of maintenance visits are most common,
-- and what are the average labor and parts costs per visit?
SELECT
    service_type,
    COUNT(*) AS total_visits,
    COUNT(*) FILTER (WHERE fault_code IS NOT NULL) AS visits_with_fault_code,
    ROUND(AVG(labor_cost), 2) AS avg_labor_cost,
    ROUND(AVG(parts_cost), 2) AS avg_parts_cost,
    ROUND(AVG(labor_cost + parts_cost), 2) AS avg_total_cost,
    ROUND(AVG(odometer_km), 0) AS avg_odometer_km
FROM service_records
GROUP BY service_type
ORDER BY total_visits DESC;


-- 6. Service Center Workload & Warranty Claim Conversion
-- Business Question: Which service locations handle the most visits,
-- and how many of those visits escalate into warranty claims?
SELECT
    l.location_name,
    l.city,
    l.country,
    COUNT(DISTINCT sr.service_record_id) AS total_service_visits,
    COUNT(DISTINCT wc.claim_id) AS warranty_claims_filed,
    ROUND(
        COUNT(DISTINCT wc.claim_id) * 100.0 / NULLIF(COUNT(DISTINCT sr.service_record_id), 0),
        2
    ) AS claim_conversion_pct
FROM locations l
LEFT JOIN service_records sr ON sr.location_id = l.location_id
LEFT JOIN warranty_claims wc ON wc.service_record_id = sr.service_record_id
GROUP BY l.location_id, l.location_name, l.city, l.country
HAVING COUNT(DISTINCT sr.service_record_id) > 0
ORDER BY total_service_visits DESC, warranty_claims_filed DESC;


-- 7. Fault Code Frequency vs. Warranty Claims
-- Business Question: How often do service visits with a recorded BMS fault
-- code lead to a warranty claim compared to visits without a fault code?
SELECT
    COALESCE(sr.fault_code, 'No Fault Code') AS fault_code_status,
    COUNT(DISTINCT sr.service_record_id) AS total_visits,
    COUNT(DISTINCT wc.claim_id) AS linked_claims,
    ROUND(
        COUNT(DISTINCT wc.claim_id) * 100.0 / NULLIF(COUNT(DISTINCT sr.service_record_id), 0),
        2
    ) AS claim_rate_pct
FROM service_records sr
LEFT JOIN warranty_claims wc ON wc.service_record_id = sr.service_record_id
GROUP BY fault_code_status
ORDER BY total_visits DESC;


-- 8. Battery vs. Non-Battery Service Visits
-- Business Question: What proportion of maintenance visits are directly
-- linked to a specific battery pack versus general vehicle service?
SELECT
    CASE WHEN battery_id IS NOT NULL THEN 'Battery-Linked Service' ELSE 'General Vehicle Service' END AS visit_scope,
    COUNT(*) AS total_visits,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS share_pct,
    ROUND(AVG(labor_cost + parts_cost), 2) AS avg_service_cost
FROM service_records
GROUP BY visit_scope
ORDER BY total_visits DESC;