-- =============================================================================
-- SIMPLIFIED VIEWS for Text-to-SQL
-- =============================================================================
-- Goal: ridurre la superficie dello schema da ~55 colonne (con quoting e NULL
-- sparsi) a un set core normalizzato. Il modello vede meno rumore e scrive SQL
-- senza quote/CAST/JSON functions nei casi comuni.
--
-- Drops implicit (non appaiono nella view):
--   * Tutte le colonne machine-type-specific (REW_*, FOLD_*, LSAW_*, BU_*, WRAP_*)
--     → NULL per 70-95% dei row, mai usate dai template synth
--   * total_no_data, *_format_combinations, Cluster_WrapperPaper_perLog,
--     WrappedPaper_perLog_meters
--
-- Rename convention:
--   "OEE[%]"           → oee
--   "Quality [%]"      → quality
--   "Availability[%]"  → availability
--   "Performance[%]"   → performance
--   "Produced_Amount"  → produced
--   "Rejected_Amount"  → rejected
--   "Average_Speed"    → avg_speed
--   "Date"             → shift_date
--   "Recipe"           → recipe
--   "Machine"          → machine_name
--   "MachineTypePosition" → machine_type
--   "FactoryName"      → factory
--   "CustomerName"     → customer
--   "CustomerID"       → customer_id
--   "JobID"            → job_id
--   "Downtime_Info"    → alarms (JSONB, unchanged type)
--
-- Derived columns:
--   shift_hour   = hour-of-day del shift_start (int 0-23)
--   alarm_count  = numero di alarm nel JSONB (int)
--   had_downtime = boolean (total_downtime > 0)
-- =============================================================================

BEGIN;

-- Drop se gia presenti (re-creation friendly)
DROP VIEW IF EXISTS v_alarm CASCADE;
DROP VIEW IF EXISTS v_recipe CASCADE;
DROP VIEW IF EXISTS v_shift CASCADE;

-- =============================================================================
-- v_shift — slim version di newshiftstats
-- =============================================================================
CREATE VIEW v_shift AS
SELECT
    -- Identity
    machine_id,
    "UniqueID"              AS unique_id,
    "JobID"                 AS job_id,
    "Machine"               AS machine_name,
    "MachineTypePosition"   AS machine_type,

    -- Organization
    "CustomerName"          AS customer,
    "CustomerID"            AS customer_id,
    "FactoryName"           AS factory,

    -- Time
    "Date"                  AS shift_date,
    shift_start,
    shift_end,
    EXTRACT(HOUR FROM shift_start)::int AS shift_hour,

    -- Recipe
    "Recipe"                AS recipe,

    -- Runtime metrics (seconds)
    total_runtime,
    total_downtime,
    runtime_below,
    runtime_above,

    -- Speed
    "Average_Speed"         AS avg_speed,

    -- Production
    "Produced_Amount"       AS produced,
    "Rejected_Amount"       AS rejected,

    -- OEE
    "OEE[%]"                AS oee,
    "Performance[%]"        AS performance,
    "Quality [%]"           AS quality,
    "Availability[%]"       AS availability,

    -- Alarms — Downtime_Info e JSONB ma contiene una stringa che e a sua volta
    -- JSON serializzato (double-encoded). Decodifichiamo a array vero qui.
    CASE
        WHEN "Downtime_Info" IS NULL THEN NULL
        WHEN jsonb_typeof("Downtime_Info") = 'array' THEN "Downtime_Info"
        WHEN jsonb_typeof("Downtime_Info") = 'string'
             THEN ("Downtime_Info" #>> '{}')::jsonb
        ELSE NULL
    END                     AS alarms,
    CASE
        WHEN "Downtime_Info" IS NULL THEN 0
        WHEN jsonb_typeof("Downtime_Info") = 'array'
             THEN jsonb_array_length("Downtime_Info")
        WHEN jsonb_typeof("Downtime_Info") = 'string'
             THEN jsonb_array_length(("Downtime_Info" #>> '{}')::jsonb)
        ELSE 0
    END                     AS alarm_count,
    (total_downtime > 0)    AS had_downtime
FROM newshiftstats;

COMMENT ON VIEW v_shift IS
    'Slim view of newshiftstats — native types, no quoting needed on identifiers, '
    'machine-type-specific cols dropped (REW_/FOLD_/LSAW_/BU/WRAP specs).';

-- =============================================================================
-- v_recipe — slim version di recipestats
-- =============================================================================
-- recipestats ha Downtime_Info come TEXT (non JSONB). Lo teniamo cosi
-- e in v_recipe NON aggiungiamo alarm_count (non parseable).

CREATE VIEW v_recipe AS
SELECT
    machine_id,
    "UniqueID"              AS unique_id,
    "JobID"                 AS job_id,
    "Machine"               AS machine_name,
    "MachineTypePosition"   AS machine_type,

    "CustomerName"          AS customer,
    "CustomerID"            AS customer_id,
    "FactoryName"           AS factory,

    "Date"                  AS shift_date,
    shift_start,
    shift_end,
    EXTRACT(HOUR FROM shift_start)::int AS shift_hour,

    "Recipe"                AS recipe,

    total_runtime,
    total_downtime,
    runtime_below,
    runtime_above,

    "Average_Speed"         AS avg_speed,
    "Produced_Amount"       AS produced,
    "Rejected_Amount"       AS rejected,

    "OEE[%]"                AS oee,
    "Performance[%]"        AS performance,
    "Quality [%]"           AS quality,
    "Availability[%]"       AS availability,

    "Downtime_Info"         AS alarms_raw,     -- TEXT, not JSONB
    (total_downtime > 0)    AS had_downtime
FROM recipestats;

COMMENT ON VIEW v_recipe IS
    'Slim view of recipestats — stessa shape di v_shift ma alarms_raw e TEXT '
    '(non JSONB). Un row per machine-recipe-shift.';

-- =============================================================================
-- v_alarm — alarm esplosi (un row per alarm event)
-- =============================================================================
-- Evita al modello di scrivere jsonb_array_elements + -> / ->>.
-- Uso: SELECT ... FROM v_alarm WHERE alarm_code = ... AND shift_date = ...

CREATE VIEW v_alarm AS
SELECT
    s.machine_id,
    s.unique_id,
    s.job_id,
    s.machine_name,
    s.machine_type,
    s.customer,
    s.factory,
    s.shift_date,
    s.shift_start,
    s.shift_end,
    s.shift_hour,
    s.recipe,
    (alarm->>'Alarm Code')::numeric::int       AS alarm_code,
    alarm->>'Alarms Description'               AS alarm_description,
    (alarm->>'Alarm Duration (sec)')::numeric  AS alarm_duration_sec,
    (alarm->>'Alarm Duration (min)')::numeric  AS alarm_duration_min,
    (alarm->>'Alarm Occurrences')::numeric::int AS alarm_occurrences
FROM v_shift s,
     LATERAL jsonb_array_elements(s.alarms) AS alarm
WHERE s.alarms IS NOT NULL
  AND jsonb_typeof(s.alarms) = 'array'
  AND jsonb_array_length(s.alarms) > 0
  AND (alarm->>'Alarm Code') IS NOT NULL;   -- skip "No Alarm Description" placeholders

COMMENT ON VIEW v_alarm IS
    'Alarm events exploded from v_shift.alarms (JSONB) — one row per alarm. '
    'Evita jsonb_array_elements nelle query downstream.';

COMMIT;

-- =============================================================================
-- TEST QUERIES (esegui manualmente per verifica)
-- =============================================================================
-- 1. Conteggio righe
-- SELECT 'v_shift' AS v, COUNT(*) FROM v_shift
-- UNION ALL SELECT 'v_recipe', COUNT(*) FROM v_recipe
-- UNION ALL SELECT 'v_alarm', COUNT(*) FROM v_alarm;
--
-- 2. Top 5 macchine per OEE
-- SELECT machine_name, AVG(oee) AS avg_oee
-- FROM v_shift
-- WHERE shift_date BETWEEN '2026-03-01' AND '2026-03-30'
-- GROUP BY machine_name
-- ORDER BY avg_oee DESC
-- LIMIT 5;
--
-- 3. Alarm piu frequenti per cliente
-- SELECT customer, alarm_code, alarm_description, COUNT(*) AS events
-- FROM v_alarm
-- GROUP BY customer, alarm_code, alarm_description
-- ORDER BY events DESC
-- LIMIT 10;
