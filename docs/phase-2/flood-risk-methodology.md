# Phase 2 — Flood Risk Methodology (`flood-heuristic-v1.0`)

> **Classification:** Initial deterministic multi-factor heuristic (`flood-heuristic-v1.0`). **Not** a calibrated hydraulic, hydrodynamic, catchment runoff, or machine-learning prediction model.  
> **Safety Rule:** Predicted risk scores, observed events/incidents, and incident verification states remain strictly separated. Neither `low` risk nor `insufficient_data` guarantees safety.

---

## 1. Input Variables, Units & Provenance

| Factor Key | Description | Unit | Saturation Constant | Nominal Weight ($w_i$) | Input Kind / Freshness Rule |
| --- | --- | --- | ---: | ---: | --- |
| `past_24h_rainfall` | Open-Meteo trailing 24h accumulated precipitation (`< current.time`) | `mm` | `100.0 mm` | `0.30` | `model_past_24h`; excluded if weather unavailable or stale (`> 60 min`) |
| `rainfall_intensity` | `max(current.precipitation_mm, recent_24h.max_hourly_mmh)` | `mm/h` | `25.0 mm/h` | `0.20` | `model_current`; excluded if weather unavailable or stale (`> 60 min`) |
| `forecast_rainfall` | Open-Meteo next 12h precipitation sum (falls back to 6h window) | `mm` | `50.0 mm` | `0.15` | `model_forecast`; excluded if weather unavailable or stale |
| `official_flood_events` | Proximity-weighted official ingested flood/storm events within `50 km` & `72 h` (`0.8` flood, `0.4` storm/cyclone $\times \max(0.25, 1 - d/50)$) | `signal` | `1.0` | `0.15` | `observed_event`; active within lookback only |
| `verified_flood_incidents` | Proximity-weighted `flood` / `urban_waterlogging` incidents within `10 km` & `12 h` (`0.70` verified, `0.45` corroborated, `0.15` under review $\times \max(0.30, 1 - d/10)$) | `signal` | `1.0` | `0.15` | `observed_incident`; **`unverified` and `rejected` reports always contribute `0.0`** |
| `satellite_flood_extent` | Intersecting persisted `SatelliteFloodExtentModel` (`persistent_surface_water` capped at `0.25`) | `water_fraction` | `1.0` | `0.05` | `satellite_extent`; excluded if `> 72 h` old or marked `uncertain` |

### Explicitly Unsupported / Missing Inputs (`missing_inputs`)
- Digital Elevation Model (`terrain_elevation_dem`)
- Terrain slope / drainage basin boundaries (`terrain_slope`)
- River proximity & vector hydrology (`hydrological_river_network`)
- Physical stream & rain-gauge station telemetry (`physical_stream_gauges`, keyed `WEATHER_API_KEY` feed)

These datasets are not loaded and therefore **never** silently contribute to scores.

---

## 2. Deterministic Formula & Re-Normalization

For each factor $i \in \{1 \dots 6\}$:

$$n_i = \begin{cases} \min\left(1.0, \max\left(0.0, \frac{x_i}{S_i}\right)\right) & \text{if input } i \text{ is available and fresh} \\ 0.0 & \text{otherwise} \end{cases}$$

Let $W_{\text{usable}} = \sum_{i \in \text{available}} w_i$. For each available factor $i$:

$$w^{\text{eff}}_i = \frac{w_i}{W_{\text{usable}}}, \qquad c_i = n_i \cdot w^{\text{eff}}_i, \qquad \text{Score} = \text{round}\left(\min\left(1.0, \sum_{i \in \text{available}} c_i\right), 4\right)$$

- Re-normalization guarantees identical weights when inputs are complete and prevents missing sensors from automatically pinning areas at artificial near-zero scores.
- **Insufficient Data Gate:** If $W_{\text{usable}} < 0.30$ **or** both active weather (`past_24h` / `intensity` / `forecast`) and ground/satellite corroboration are absent, the engine returns:
  - `risk_score = null`
  - `risk_level = "insufficient_data"`

---

## 3. Risk Classification Thresholds

| Score Range | `risk_level` | Interpretation |
| --- | --- | --- |
| `null` ($W_{\text{usable}} < 0.30$) | `insufficient_data` | Insufficient current weather or ground evidence to classify risk. |
| `[0.00, 0.25)` | `low` | Lower estimated flood signals in available inputs; **not a guarantee of safety**. |
| `[0.25, 0.50)` | `moderate` | Moderate precipitation or nearby flood indicators; monitor conditions. |
| `[0.50, 0.75)` | `high` | Significant rainfall accumulation, intensity, and/or flood corroboration. |
| `[0.75, 1.00]` | `critical` | Severe combined rainfall and/or verified multi-source flood indicators. |

---

## 4. Independent Confidence Calculation

Confidence measures **input completeness, freshness, and corroboration**, completely independent of whether flood severity is high or low:

1. Start with baseline weight completeness: $C = 0.65 \cdot W_{\text{usable}}$.
2. Add `+0.15` if current non-stale weather (`past_24h`, `intensity`, or `forecast`) is available.
3. Add `+0.10` if at least one ground or satellite corroboration factor (`official_flood_events`, `verified_flood_incidents`, or `satellite_flood_extent`) is present.
4. Apply `× 0.70` penalty if only stale weather exists.
5. **Hard Cap (`0.85`):** Confidence is capped at `0.85` because DEM terrain, slope, river network, and physical gauge datasets remain unconfigured (`"Terrain elevation/slope..."` always surfaced in `missing_inputs`).

| `confidence_score` | `confidence_level` | Meaning |
| --- | --- | --- |
| `== 0.0` or `< 0.25` | `insufficient` | Critical inputs absent or stale (`W_usable` very low). |
| `[0.25, 0.45)` | `low` | Partial evidence (e.g., events without live rainfall); threshold drafts suppressed (`suppressed_low_confidence`). |
| `[0.45, 0.70)` | `medium` | Current multi-horizon Open-Meteo rainfall available (terrain/gauges still absent). |
| `[0.70, 0.85]` | `high` | Current rainfall corroborated by official events, verified incidents, or satellite extent. |

---

## 5. Worked Example Calculations

### Example A — Heavy Monsoon Event + Verified Citizen Report
- Inputs: `past_24h = 96 mm`, `current = 25 mm/h`, `forecast_12h = 48 mm`, `official_events = 0`, `verified_incidents = 1` at `0 km` (`raw = 0.70`), `satellite = unavailable`
- Available nominal weights: `0.30 + 0.20 + 0.15 + 0.15 = 0.80` (`>= 0.30`)
- Normalized values: `[0.96, 1.00, 0.96, 0.70]`
- Score: `(0.30*0.96 + 0.20*1.00 + 0.15*0.96 + 0.15*0.70) / 0.80 = 0.737 / 0.80 = 0.9213` → **`critical`**
- Confidence: `0.65*0.80 + 0.15 + 0.10 = 0.77` → **`high`**

### Example B — Official Event + Verified Incident When Open-Meteo Times Out
- Inputs: Weather `timeout` (unavailable), `official_event = 1` (`0.80` at `0 km`), `verified_incident = 1` (`0.70` at `0 km`)
- `W_usable = 0.15 + 0.15 = 0.30` (`>= 0.30`)
- Score: `0.50*0.80 + 0.50*0.70 = 0.7500` → **`critical`** (reflecting active confirmed events)
- Confidence: `0.65*0.30 + 0.10 = 0.295` → **`low`** (`< 0.45`)
- Alert status: `suppressed_low_confidence` (preventing blind automated threshold crossing without complete weather context).

---

## 6. Known Limitations
1. Open-Meteo values are ~11 km / ~110 m gridded NWP estimates, not street-level gauges.
2. Does not model flash-flood routing, dam releases, storm surge, coastal tides, or urban sewer capacity.
3. Reference cells (`±0.025°`, `is_extent_polygon: false`) are map anchors, not flood inundation boundaries.
