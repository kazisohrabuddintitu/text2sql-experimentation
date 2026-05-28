# Schema Simplification — Views

**Data**: 2026-04-23
**File SQL**: `schema/views.sql` (applicato al DB `manufact`)

## Motivazione

Lo schema base (`newshiftstats`, `recipestats`) ha ~55 colonne, di cui **~30 machine-type-specific** sono NULL per il 70-94% delle righe e **mai referenziate** dai template/personas del generatore synth. Inoltre molte colonne richiedono quoting (`"OEE[%]"`, `"Produced_Amount"`, `"Date"`) → rumore aggiuntivo nel prompt del modello.

Obiettivo: ridurre superficie schema da 55 → ~28 colonne normalizzate, eliminare quoting nei casi comuni, esplodere il JSONB degli alarm.

## Cosa è stato creato

| View | Righe | Sostituisce | Note |
|------|-------|-------------|------|
| `v_shift` | 100 | `newshiftstats` | 28 col vs 55, nomi lowercase, no quote |
| `v_recipe` | 100 | `recipestats` | stessa shape di v_shift, `alarms_raw` è TEXT |
| `v_alarm` | 359 | — | allarmi esplosi, 1 row per evento |

## Colonne rimosse (rationale: NULL >70% + zero uso)

- **REW**: `REW_PerforationLenght`, `REW_SheetsNumber`, `avg_Log_SheetsNumber_REW`, `avg_Log_Diameter_REW`, `avg_Core_Diameter_REW`, `avg_Log_PerforationLenght_REW`
- **LSAW**: `avg_CuttingLenght_LSAW`, `avg_Lenght_LSAW`, `avg_LastTrimLenght_LSAW`, `LSAW_format_combinations`
- **WRAP**: `avg_RollDiameter_WRAP`, `avg_RollLength_WRAP`, `avg_RollIntoProduct_WRAP_BU`, `WRAP_format_combinations`, `WrappedPaper_perLog_meters`, `Cluster_WrapperPaper_perLog`
- **BU/BUND**: `avg_PackWidth_BU`, `avg_PackDepth_BU`, `avg_PackHeight_BU`, `BUND_format_combinations`
- **FOLD**: `FOLD_Sheet_Lenght`, `FOLD_Sheet_Number`, `avg_Sheet_Number_FOLD`, `avg_Sheet_Lenght_FOLD`, `avg_PaperWays_Number`, `avg_Log_Height`
- **F_LS_BN**: `avg_LogLenght_F_LS_BN`, `avg_CutNumber_F_LS_BN`, `avg_CutLenght_F_LS_BN`
- **Altri**: `total_no_data` (sempre 0)

## Rinominazioni

| Prima (quoted) | Dopo | Prima (quoted) | Dopo |
|----------------|------|----------------|------|
| `"OEE[%]"` | `oee` | `"Date"` | `shift_date` |
| `"Quality [%]"` | `quality` | `"Recipe"` | `recipe` |
| `"Availability[%]"` | `availability` | `"Machine"` | `machine_name` |
| `"Performance[%]"` | `performance` | `"MachineTypePosition"` | `machine_type` |
| `"Produced_Amount"` | `produced` | `"CustomerName"` | `customer` |
| `"Rejected_Amount"` | `rejected` | `"CustomerID"` | `customer_id` |
| `"Average_Speed"` | `avg_speed` | `"FactoryName"` | `factory` |
| `"Downtime_Info"` | `alarms` (JSONB decodificato) | `"JobID"` | `job_id` |

## Colonne derivate aggiunte

| Colonna | Tipo | Formula |
|---------|------|---------|
| `shift_hour` | int | `EXTRACT(HOUR FROM shift_start)` |
| `alarm_count` | int | numero alarm nel JSONB |
| `had_downtime` | bool | `total_downtime > 0` |

## `v_alarm` — alarm esplosi

Un row per evento alarm. Evita al modello di scrivere `jsonb_array_elements` + `->>`.

Colonne: `machine_id`, `customer`, `factory`, `shift_date`, `shift_hour`, `recipe`, `alarm_code` (int), `alarm_description`, `alarm_duration_sec`, `alarm_duration_min`, `alarm_occurrences`.

## Scoperte tecniche

1. **`Downtime_Info` è double-encoded JSON** — JSONB di tipo `string` contenente un array serializzato. Decodifica corretta: `("Downtime_Info" #>> '{}')::jsonb`. `v_shift` lo gestisce trasparentemente.
2. **`Alarm Code` può essere stringa `"0.0"`** — cast a `::numeric::int`, non `::int` diretto (error: `invalid input syntax for type integer`).
3. **Placeholder `"Alarm Code": null` + `"No Alarm Description"`** — 12 shift hanno il placeholder invece di un vero alarm → `v_alarm` li filtra con `alarm->>'Alarm Code' IS NOT NULL`.
4. **100 righe per tabella**, non 898/908 come dice `CLAUDE.md` (probabilmente stale).

## Before / after

**Produzione per customer/factory**
```sql
-- Prima
SELECT "CustomerName", "FactoryName",
       AVG("OEE[%]"), SUM("Produced_Amount")
FROM newshiftstats
WHERE "Date" >= '2026-03-01'
GROUP BY "CustomerName", "FactoryName";

-- Dopo
SELECT customer, factory, AVG(oee), SUM(produced)
FROM v_shift
WHERE shift_date >= '2026-03-01'
GROUP BY customer, factory;
```

**Alarm analysis**
```sql
-- Prima
SELECT machine_id, alarm->>'Alarm Code' AS code,
       (alarm->>'Alarm Duration (min)')::numeric AS dur
FROM newshiftstats,
     LATERAL jsonb_array_elements(("Downtime_Info" #>> '{}')::jsonb) AS alarm
WHERE "Date" = '2026-03-15';

-- Dopo
SELECT machine_id, alarm_code, alarm_duration_min
FROM v_alarm
WHERE shift_date = '2026-03-15';
```

## Impatto sul synth pipeline

Le tabelle originali sono intatte — le view sono additive, non distruttive. Scenari d'uso:

- **A)** Tenere tabelle+view, aggiungere schema delle view come alternativa leggera (`schema_views.txt`) da passare al generatore per dataset "easy"
- **B)** Switch completo del synth a `v_shift`/`v_alarm` — regenerare tutti i dati sintetici sulle view (system prompt più corto, SQL più pulito)
- **C)** Hybrid: query easy/medium su view, hard (con specs machine-specific) su tabelle originali

Scelta consigliata: **B** per il prossimo round di generation (massimo ROI), **C** se vuoi preservare coverage delle specs di macchina.

## Prossimi passi

- [ ] Aggiornare `schema/schema_combined.txt` → aggiungere sezione sulle view o creare `schema_views.txt`
- [ ] Aggiornare `synth/config.py` `VALID_COLUMNS` con i nomi nuovi
- [ ] Aggiornare system prompt dei personas synth a puntare a `v_shift`/`v_alarm`
- [ ] Rigenerare `data_profile.json` con stats sulle view
- [ ] Re-training: un giro SFT con dati generati dalle view → misurare miglioramento vs baseline tabelle quoted

## Re-applicare le view

```bash
docker exec -i text2sql-pg psql -U text2sql -d manufact < schema/views.sql
```

Idempotente (DROP IF EXISTS + CREATE), safe da rieseguire.
