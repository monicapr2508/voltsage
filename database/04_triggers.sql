-- ============================================================================
-- VoltSage - EV Battery Lifecycle & Warranty Intelligence System
-- File: 04_triggers.sql
-- Purpose: Implement business-rule validation triggers that span multiple
--          tables or require deferred commit-time verification.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Battery Compatibility & Effective Date Validation
--    Fires before inserting or updating an assignment in
--    vehicle_battery_assignments.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_validate_battery_compatibility()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_vehicle_model_id  INT;
    v_battery_model_id  INT;
    v_install_date_utc  DATE;
    v_is_valid          BOOLEAN;
BEGIN
    SELECT vehicle_model_id INTO v_vehicle_model_id
    FROM vehicles
    WHERE vehicle_id = NEW.vehicle_id;

    SELECT battery_model_id INTO v_battery_model_id
    FROM batteries
    WHERE battery_id = NEW.battery_id;

    -- Cast TIMESTAMPTZ to UTC date consistently for date-range comparison
    v_install_date_utc := (NEW.installed_at AT TIME ZONE 'UTC')::DATE;

    SELECT EXISTS (
        SELECT 1
        FROM vehicle_battery_compatibility vbc
        WHERE vbc.vehicle_model_id = v_vehicle_model_id
          AND vbc.battery_model_id = v_battery_model_id
          AND vbc.compatibility_status = 'approved'
          AND v_install_date_utc >= vbc.effective_from
          AND (vbc.effective_to IS NULL OR v_install_date_utc <= vbc.effective_to)
    ) INTO v_is_valid;

    IF NOT v_is_valid THEN
        RAISE EXCEPTION
            'Battery model % is not approved/effective for vehicle model % on UTC date %.',
            v_battery_model_id, v_vehicle_model_id, v_install_date_utc
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_validate_battery_compatibility
    BEFORE INSERT OR UPDATE OF vehicle_id, battery_id, installed_at
    ON vehicle_battery_assignments
    FOR EACH ROW
    EXECUTE FUNCTION fn_validate_battery_compatibility();

-- ----------------------------------------------------------------------------
-- 2. Exactly One Approved Default Battery Model per Vehicle Model
--    Deferred constraint triggers evaluated at COMMIT so a new vehicle model
--    and its default compatibility row can be inserted in the same transaction.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_check_single_approved_default_battery()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_model_id      INT;
    v_default_count INT;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_model_id := OLD.vehicle_model_id;
    ELSE
        v_model_id := NEW.vehicle_model_id;
    END IF;

    -- If the vehicle model itself was deleted, skip check
    IF NOT EXISTS (
        SELECT 1 FROM vehicle_models WHERE vehicle_model_id = v_model_id
    ) THEN
        RETURN NULL;
    END IF;

    SELECT COUNT(*) INTO v_default_count
    FROM vehicle_battery_compatibility
    WHERE vehicle_model_id = v_model_id
      AND is_default = TRUE
      AND compatibility_status = 'approved';

    IF v_default_count <> 1 THEN
        RAISE EXCEPTION
            'Vehicle model % must have exactly 1 approved default battery compatibility row at COMMIT (found %).',
            v_model_id, v_default_count
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER ctrg_vehicle_model_requires_default
    AFTER INSERT
    ON vehicle_models
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    EXECUTE FUNCTION fn_check_single_approved_default_battery();

CREATE CONSTRAINT TRIGGER ctrg_vbc_preserves_default
    AFTER UPDATE OR DELETE
    ON vehicle_battery_compatibility
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    EXECUTE FUNCTION fn_check_single_approved_default_battery();

-- ----------------------------------------------------------------------------
-- 3. Service-Date Temporal Validation
--    Ensures a service record does not reference an assignment that was
--    inactive on service_date (inclusive of removal date for swap visits).
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_validate_service_record_date()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_install_date_utc  DATE;
    v_remove_date_utc   DATE;
BEGIN
    -- Non-battery service visits have no assignment to validate
    IF NEW.assignment_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT
        (installed_at AT TIME ZONE 'UTC')::DATE,
        (removed_at AT TIME ZONE 'UTC')::DATE
    INTO v_install_date_utc, v_remove_date_utc
    FROM vehicle_battery_assignments
    WHERE assignment_id = NEW.assignment_id;

    IF NEW.service_date < v_install_date_utc
       OR (v_remove_date_utc IS NOT NULL AND NEW.service_date > v_remove_date_utc) THEN
        RAISE EXCEPTION
            'Service date % is outside battery assignment % active window [% to %].',
            NEW.service_date,
            NEW.assignment_id,
            v_install_date_utc,
            COALESCE(v_remove_date_utc::TEXT, 'ACTIVE')
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_validate_service_record_date
    BEFORE INSERT OR UPDATE OF assignment_id, service_date
    ON service_records
    FOR EACH ROW
    EXECUTE FUNCTION fn_validate_service_record_date();

-- ----------------------------------------------------------------------------
-- 4. Warranty Claim Date & 30-Day Post-Removal Grace Period Validation
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_validate_warranty_claim_date()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_install_date_utc  DATE;
    v_remove_date_utc   DATE;
    c_grace_days        CONSTANT INT := 30;
BEGIN
    SELECT
        (installed_at AT TIME ZONE 'UTC')::DATE,
        (removed_at AT TIME ZONE 'UTC')::DATE
    INTO v_install_date_utc, v_remove_date_utc
    FROM vehicle_battery_assignments
    WHERE assignment_id = NEW.assignment_id;

    -- Case A: Claim filed before the pack was installed
    IF NEW.filed_date < v_install_date_utc THEN
        RAISE EXCEPTION
            'Warranty claim filed_date (%) cannot precede battery installation date (%).',
            NEW.filed_date, v_install_date_utc
            USING ERRCODE = 'check_violation';
    END IF;

    -- Case B: Active pack or claim filed on/before removal date
    IF v_remove_date_utc IS NULL OR NEW.filed_date <= v_remove_date_utc THEN
        IF NEW.is_post_removal_claim = TRUE THEN
            RAISE EXCEPTION
                'Warranty claim filed_date (%) is within active assignment; is_post_removal_claim must be FALSE.',
                NEW.filed_date
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    -- Case C: Claim filed after removal date (must be flagged and <= 30 days)
    IF NEW.is_post_removal_claim = FALSE THEN
        RAISE EXCEPTION
            'Warranty claim filed_date (%) is after removal date (%); is_post_removal_claim must be TRUE with a valid reason.',
            NEW.filed_date, v_remove_date_utc
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.filed_date > (v_remove_date_utc + c_grace_days) THEN
        RAISE EXCEPTION
            'Warranty claim filed_date (%) exceeds the % -day post-removal grace period (removed on %).',
            NEW.filed_date, c_grace_days, v_remove_date_utc
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_validate_warranty_claim_date
    BEFORE INSERT OR UPDATE OF assignment_id, filed_date, is_post_removal_claim, post_removal_reason
    ON warranty_claims
    FOR EACH ROW
    EXECUTE FUNCTION fn_validate_warranty_claim_date();