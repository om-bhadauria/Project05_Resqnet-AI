# PHASE 2 — FLOOD RISK METHODOLOGY (`flood-heuristic-v1.0`)

**Classification:** Deterministic, explainable multi-factor heuristic (`flood-heuristic-v1.0`). **Not** a calibrated hydraulic, hydrodynamic, catchment runoff, or machine-learning model.  
**Previous Notes:** [flood-risk-methodology.md](file:///e:/project/RESQNET-AI/docs/phase-2/flood-risk-methodology.md)

## 1. Input Normalization & Weights

| Factor | Input & Time Window | Unit | Saturation ($S_i$) | Nominal Weight ($w_i$) | Exclusion / Guard Rules |
| --- | --- | --- | ---: | ---: | --- |
| `past_24h_rainfall` | Trailing 24h model sum (`< current.time`) | `mm` | `100.0` | `0.30` | Excluded if weather unavailable or stale; negative/NaN raises `ValueError` |
| `rainfall_intensity` | `max(current.precipitation_mm, recent_24h.max_hourly_mmh)` | `mm/h` | `25.0` | `0.20` | Excluded if weather unavailable or stale |
| `forecast_rainfall` | Next 12h forecast sum (falls back to 6h) | `mm` | `50.0` | `0.15` | Explicit `model_forecast`, never labeled observed |
| `official_flood_events` | Within `50 km`, `72 h` (`0.8` flood, `0.4` storm/cyclone `× max(0.25, 1 - d/50)`) | `signal` | `1.0` | `0.15` | Excludes `rejected`, `confirmed`/`suspected` duplicates, and duplicate fingerprints |
| `verified_flood_incidents` | Within `10 km`, `12 h` (`0.70` verified, `0.45` corroborated, `0.15` under review `× max(0.30, 1 - d/10)`) | `signal` | `1.0` | `0.15` | `unverified` and `rejected` reports ALWAYS contribute `0.0`; duplicate IDs ignored |
| `satellite_flood_extent` | Intersecting persisted `SatelliteFloodExtentModel` | `water_fraction` | `1.0` | `0.05` | Excluded if `> 72 h` old or marked `uncertain`; persistent water capped at `0.25` |

## 2. Score Normalization & Classification Thresholds

1. $n_i = \min(1.0, \max(0.0, x_i / S_i))$ when available and fresh; $0.0$ otherwise.
2. $W_{\text{usable}} = \sum_{i \in \text{usable}} w_i$, $w^{\text{eff}}_i = w_i / W_{\text{usable}}$, $\text{risk\_score} = \text{round}(\min(1.0, \sum n_i w^{\text{eff}}_i), 4)$.
3. **Insufficient Data Gate:** If $W_{\text{usable}} < 0.30$ OR neither active weather nor ground/satellite corroboration exists, `risk_score = None` and `risk_level = "insufficient_data"`.
4. **Thresholds (in `[0.0, 1.0]`):**
   - `< 0.25` -> `low` (never a guarantee of safety)
   - `[0.25, 0.50)` -> `moderate`
   - `[0.50, 0.75)` -> `high`
   - `[0.75, 1.00]` -> `critical`

## 3. Independent Confidence Score & Level

Confidence measures **input completeness, freshness, and corroboration**, decoupled from flood severity:
- $C = 0.0$ if $W_{\text{usable}} == 0$ (`"insufficient"`).
- Otherwise: $C = 0.65 \cdot W_{\text{usable}} + (0.15 \text{ if active weather}) + (0.10 \text{ if ground/satellite corroboration})$, multiplied by `0.70` when only stale weather exists, bounded `[0.05, 0.85]`.
- **Hard `0.85` Cap:** Confidence cannot exceed `0.85` while `terrain_elevation_dem`, `terrain_slope`, `hydrological_river_network`, and `physical_stream_gauges` remain absent.
- Levels: `< 0.25` -> `insufficient`; `[0.25, 0.45)` -> `low`; `[0.45, 0.70)` -> `medium`; `[0.70, 0.85]` -> `high`.

## 4. Known Scientific Limitations
- Gridded Open-Meteo model values (~11 km / ~110 m rounded cache key), not physical rain-gauge station telemetry.
- No DEM elevation, slope, drainage capacity, dam releases, river hydrographs, or coastal surge modeling.
- Synthetic `±0.025°` reference cells (`is_extent_polygon: false`) represent map inspection anchors, not floodwater boundaries.
