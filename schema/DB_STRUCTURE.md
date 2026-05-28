# Database Structure — `manufact`

PostgreSQL 17 @ `localhost:5433` · User: `text2sql` · Sample data: 2026-03-01 → 2026-03-30

## Overview

| Object | Type | Rows |
|--------|------|------|
| `newshiftstats` | TABLE | 100 |
| `recipestats` | TABLE | 100 |
| `reelchange` | TABLE | 100 |
| `reelstatistics` | TABLE | 100 |
| `v_shift` | VIEW | 100 |
| `v_recipe` | VIEW | 100 |
| `v_alarm` | VIEW | 359 |

**JOIN keys** (applica sia a tabelle che a view):
- `newshiftstats` ↔ `recipestats`: `machine_id, shift_start, shift_end`
- `newshiftstats` ↔ `reelchange`: `machine_id, shift_start, shift_end`
- `newshiftstats` ↔ `reelstatistics`: `machine_id, shift_start, shift_end`

---

## TABLE `newshiftstats` (54 colonne)

Una riga per machine per shift (turno 8h).

### Identity & time
| Column | Type | Quote? | Notes |
|--------|------|--------|-------|
| `machine_id` | text | no | Full ID, es. `CARDINAL_TISSUE.20360_REW_TISSUEDATA` |
| `shift_start` | timestamp | no | |
| `shift_end` | timestamp | no | |
| `Date` | date | **sì** | Shift date |
| `Recipe` | text | **sì** | Può essere comma-separated |

### Runtime (bigint, seconds)
| Column | Type | Quote? |
|--------|------|--------|
| `total_runtime` | bigint | no |
| `total_downtime` | bigint | no |
| `runtime_below` | bigint | no |
| `runtime_above` | bigint | no |
| `total_no_data` | bigint | no |

### KPI (double, %)
| Column | Type | Quote? |
|--------|------|--------|
| `OEE[%]` | double | **sì** |
| `Performance[%]` | double | **sì** |
| `Quality [%]` | double | **sì** (contiene spazio!) |
| `Availability[%]` | double | **sì** |

### Production
| Column | Type | Quote? |
|--------|------|--------|
| `Average_Speed` | double | **sì** |
| `Produced_Amount` | double | **sì** |
| `Rejected_Amount` | double | **sì** |

### REW specs (sparse — solo Rewinder)
`REW_PerforationLenght`, `REW_SheetsNumber`, `avg_Log_SheetsNumber_REW`, `avg_Log_PerforationLenght_REW`, `avg_Log_Diameter_REW`, `avg_Core_Diameter_REW` — all double, all **quoted**.

### LSAW specs (sparse — solo Logsaw)
`avg_CuttingLenght_LSAW`, `avg_Lenght_LSAW`, `avg_LastTrimLenght_LSAW`, `LSAW_format_combinations` — quoted.

### WRAP specs (sparse — solo Wrapper)
`avg_RollDiameter_WRAP`, `avg_RollLength_WRAP`, `avg_RollIntoProduct_WRAP_BU`, `WRAP_format_combinations`, `WrappedPaper_perLog_meters`, `Cluster_WrapperPaper_perLog` — quoted.

### BU specs (sparse — solo Bundler)
`avg_PackWidth_BU`, `avg_PackDepth_BU`, `avg_PackHeight_BU`, `BUND_format_combinations` — quoted.

### FOLD specs (sparse — solo Folding)
`FOLD_Sheet_Lenght`, `FOLD_Sheet_Number`, `avg_Sheet_Number_FOLD`, `avg_Sheet_Lenght_FOLD`, `avg_PaperWays_Number`, `avg_Log_Height`, `avg_LogLenght_F_LS_BN`, `avg_CutNumber_F_LS_BN`, `avg_CutLenght_F_LS_BN` — quoted.

### Alarms
| Column | Type | Notes |
|--------|------|-------|
| `Downtime_Info` | jsonb | **Double-encoded**: JSONB di tipo `string` contenente array JSON serializzato. Decode: `("Downtime_Info" #>> '{}')::jsonb` |

### Organization
| Column | Type | Quote? |
|--------|------|--------|
| `Machine` | text | **sì** | Human-readable (`Rewinder`, `Logsaw 1`, ecc.) |
| `MachineTypePosition` | text | **sì** | Code: REW, LS1, WR1, BU1, FOLD, F_GS1, F_BN1 |
| `JobID` | text | **sì** |
| `UniqueID` | text | **sì** |
| `FactoryName` | text | **sì** |
| `CustomerName` | text | **sì** |
| `CustomerID` | text | **sì** |

---

## TABLE `recipestats` (55 colonne)

Stessa struttura di `newshiftstats` ma **una riga per machine × recipe × shift**.

### Differenze chiave vs `newshiftstats`
| Aspetto | newshiftstats | recipestats |
|---------|---------------|-------------|
| Granularità | per shift | per recipe in shift |
| `Recipe` | può essere comma-separated | singolo recipe |
| `Downtime_Info` | **JSONB** | **TEXT** (no JSON functions!) |

### Naming differences
| newshiftstats | recipestats |
|---------------|-------------|
| `avg_CuttingLenght_LSAW` | `avg_Log_CuttingLenght_LSAW` |
| `avg_Lenght_LSAW` | `avg_Log_Lenght_LSAW` |
| `avg_LastTrimLenght_LSAW` | `avg_Log_LastTrimLenght_LSAW` |
| `avg_PackWidth_BU` | `avg_PackWidth_BUND` |
| `avg_PackDepth_BU` | `avg_PackDepth_BUND` |
| `avg_PackHeight_BU` | `avg_PackHeight_BUND` |
| `avg_RollIntoProduct_WRAP_BU` | `avg_RollIntoProduct_BUND` |
| `avg_Log_Height` | `avg_Log_Height_FOLD` |

### WRAP extra (solo in recipestats)
`avg_NumberRollWrapperDepth_WRAP`, `avg_NumberRollWrapperWidth_WRAP`, `avg_NumberRollWrapperHeight_WRAP` — double, quoted.

### FOLD naming diff
| newshiftstats | recipestats |
|---------------|-------------|
| `avg_LogLenght_F_LS_BN` | `avg_LogLenght_F_LS` |
| `avg_CutNumber_F_LS_BN` | `avg_CutNumber_F_LS` |
| — | `avg_SheetLenght_F_LS_BN` (solo qui) |

---

## TABLE `reelchange` (23 colonne)

Un evento per reel change.

### Identity & time
| Column | Type | Quote? |
|--------|------|--------|
| `machine_id` | text | no |
| `shift_start`, `shift_end` | timestamp | no |
| `Date` | date | **sì** |
| `start_reel_change` | timestamp | no | Preciso evento |

### Unwinder & dimensions
| Column | Type | Quote? | Notes |
|--------|------|--------|-------|
| `UNW_selected` | text | **sì** | `UNW1` / `UNW2` |
| `Starting_previous_reel` | int | **sì** | mm |
| `End_previous_reel_(mm)` | int | **sì** | |
| `Start_new_reel_(mm)` | int | **sì** | |
| `End_previous_reel_[%]` | double | **sì** | |
| `Start_new_reel_[%]` | double | **sì** | |

### Recipe tracking
| Column | Type | Quote? |
|--------|------|--------|
| `Recipe_before_reelChange` | text | **sì** |
| `Recipe_after_reelChange` | text | **sì** |

### Downtime
| Column | Type | Quote? | Notes |
|--------|------|--------|-------|
| `Reel_Downtime_duration_min` | double | **sì** | |
| `downtime_duration_min` | double | no | |
| `Duration cluster` | text | **sì** | `Low` / `Medium` / `High` (attenzione allo spazio!) |
| `Line_productivity_status` | text | **sì** | |

### Organization
Tutti quoted: `MachineTypePosition`, `JobID`, `UniqueID`, `FactoryName`, `CustomerName`, `CustomerID`.

---

## TABLE `reelstatistics` (18 colonne)

Una riga per reel per product combination.

### Identity & time
| Column | Type | Quote? |
|--------|------|--------|
| `machine_id` | text | no |
| `shift_start`, `shift_end` | timestamp | no |
| `Date` | date | **sì** |
| `Unwinding_start` | timestamp | **sì** |

### Reel & production
| Column | Type | Quote? |
|--------|------|--------|
| `UNW_selected` | text | **sì** |
| `Start_reel_(mm)` | real | **sì** |
| `End_reel_(mm)` | real | **sì** |
| `Logs_produced` | double | **sì** |
| `Unwound_paper` | double | **sì** | Meters |
| `ReelDuration_min` | double | **sì** |
| `Product combination` | text | **sì** | Es: `Sheets Number = 500, Log Diameter = 196, Perf. Length = 208.0` |

### Organization
Tutti quoted: `MachineTypePosition`, `JobID`, `UniqueID`, `FactoryName`, `CustomerName`, `CustomerID`.

---

## VIEW `v_shift` (27 colonne) — slim `newshiftstats`

**Tutti i nomi lowercase senza quote.** Colonne machine-type-specific rimosse.

| Column | Type | Source / Formula |
|--------|------|------------------|
| `machine_id` | text | passthrough |
| `unique_id` | text | ← `UniqueID` |
| `job_id` | text | ← `JobID` |
| `machine_name` | text | ← `Machine` |
| `machine_type` | text | ← `MachineTypePosition` |
| `customer` | text | ← `CustomerName` |
| `customer_id` | text | ← `CustomerID` |
| `factory` | text | ← `FactoryName` |
| `shift_date` | date | ← `Date` |
| `shift_start` | timestamp | passthrough |
| `shift_end` | timestamp | passthrough |
| `shift_hour` | int | **derived**: `EXTRACT(HOUR FROM shift_start)` |
| `recipe` | text | ← `Recipe` |
| `total_runtime` | bigint | passthrough |
| `total_downtime` | bigint | passthrough |
| `runtime_below` | bigint | passthrough |
| `runtime_above` | bigint | passthrough |
| `avg_speed` | double | ← `Average_Speed` |
| `produced` | double | ← `Produced_Amount` |
| `rejected` | double | ← `Rejected_Amount` |
| `oee` | double | ← `OEE[%]` |
| `performance` | double | ← `Performance[%]` |
| `quality` | double | ← `Quality [%]` |
| `availability` | double | ← `Availability[%]` |
| `alarms` | jsonb | **decoded** from double-encoded `Downtime_Info` |
| `alarm_count` | int | **derived**: `jsonb_array_length` of decoded alarms |
| `had_downtime` | boolean | **derived**: `total_downtime > 0` |

**Droppate**: tutte le colonne REW_/FOLD_/LSAW_/BU_/WRAP_ specs, `total_no_data`, `WrappedPaper_perLog_meters`, `Cluster_WrapperPaper_perLog`, `*_format_combinations`.

---

## VIEW `v_recipe` (26 colonne) — slim `recipestats`

Stessa struttura di `v_shift` con 2 differenze:
- `alarms_raw` (text, non JSONB — la tabella sorgente è TEXT)
- no `alarm_count` (non parseable senza doppio parse)

---

## VIEW `v_alarm` (17 colonne) — alarm esplosi

Un row per evento alarm individuale. Filtra placeholder `"No Alarm Description"`.

| Column | Type | Source |
|--------|------|--------|
| `machine_id` | text | v_shift |
| `unique_id` | text | v_shift |
| `job_id` | text | v_shift |
| `machine_name` | text | v_shift |
| `machine_type` | text | v_shift |
| `customer` | text | v_shift |
| `factory` | text | v_shift |
| `shift_date` | date | v_shift |
| `shift_start` | timestamp | v_shift |
| `shift_end` | timestamp | v_shift |
| `shift_hour` | int | v_shift |
| `recipe` | text | v_shift |
| `alarm_code` | int | `alarm->>'Alarm Code'` cast `numeric::int` |
| `alarm_description` | text | `alarm->>'Alarms Description'` |
| `alarm_duration_sec` | numeric | `alarm->>'Alarm Duration (sec)'` |
| `alarm_duration_min` | numeric | `alarm->>'Alarm Duration (min)'` |
| `alarm_occurrences` | int | `alarm->>'Alarm Occurrences'` cast `numeric::int` |

---

## Regole SQL

### Colonne: quando quotare
- **Sempre** quotate: colonne con maiuscole (`"Date"`, `"Machine"`, `"Recipe"`), con parentesi (`"OEE[%]"`, `"(mm)"`), con spazi (`"Quality [%]"`, `"Duration cluster"`, `"Product combination"`)
- **Mai** quotate: lowercase senza special chars (`machine_id`, `shift_start`, `total_runtime`, `total_downtime`, `runtime_below`, `runtime_above`, `total_no_data`, `downtime_duration_min`, `start_reel_change`)

### Tipi nativi — NO CAST per numeric
Le colonne numeriche sono già `double precision` / `bigint` / `integer`. **Non serve `CAST(... AS NUMERIC)`**.

### Date
`"Date"` è di tipo `date`. Usa literal ISO diretto: `"Date" >= '2026-03-01'`. Funzionano `CURRENT_DATE`, `INTERVAL`, `DATE_TRUNC`.

### Downtime_Info su `newshiftstats`
**JSONB double-encoded** — contiene una stringa con JSON array serializzato. Due opzioni:
1. **Preferito**: usa `v_alarm` (view già esplosa)
2. Manuale:
   ```sql
   SELECT alarm->>'Alarm Code' AS code
   FROM newshiftstats,
        LATERAL jsonb_array_elements(("Downtime_Info" #>> '{}')::jsonb) AS alarm
   WHERE jsonb_typeof("Downtime_Info") = 'string';
   ```

### Downtime_Info su `recipestats`
**TEXT, non JSONB.** Non usare `jsonb_*` functions.

---

## Enumerazioni note

| Campo | Valori |
|-------|--------|
| `MachineTypePosition` | REW, LS1, WR1, BU1, FOLD, F_GS1, F_BN1 |
| `Machine` | Rewinder, Logsaw 1, Wrapper 1, Bundler 1, Folding Head, Folding Gangsaw 1, Folding Bander 1 |
| `UNW_selected` | UNW1, UNW2 |
| `Duration cluster` | Low, Medium, High |

### Distribuzione `MachineTypePosition` (100 righe `newshiftstats`)
| Type | Rows | % |
|------|------|---|
| LS1 | 31 | 31% |
| REW | 29 | 29% |
| FOLD | 17 | 17% |
| BU1 | 11 | 11% |
| WR1 | 6 | 6% |
| F_BN1 | 4 | 4% |
| F_GS1 | 2 | 2% |

### Customers & Factories (7 customer / 10 factory)
- Customer A → Customer A
- Customer B → Customer B
- Customer E → Customer E
- Customer F → Customer F, Customer F (Site 1), Customer F (Site 2), Customer F (Site 3)
- Cartindustria Veneta → Cartindustria Veneta
- Customer C → Customer C (Europe)
- CLARAMAX → Claramax
