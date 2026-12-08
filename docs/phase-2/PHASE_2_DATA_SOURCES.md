# PHASE 2 — DATA SOURCES, SATELLITE & PHYSICAL LIMITATIONS

**Previous Notes:** [data-sources.md](file:///e:/project/RESQNET-AI/docs/phase-2/data-sources.md) & [limitations.md](file:///e:/project/RESQNET-AI/docs/phase-2/limitations.md)

| Data Source | Provider / Module | Mode & Freshness | Distinction & Limitations |
| --- | --- | --- | --- |
| **Open-Meteo Gridded Rainfall & Forecast** | `OpenMeteoProvider` (`open_meteo`) | Keyless HTTPS (`RESQNET_WEATHER_PROVIDER=open_meteo`), 60m stale threshold, 60s cache | Past 24h accumulation (`model_past_24h`), current rate (`model_current`), and 6h/12h forecast (`model_forecast`) strictly separated. Timeouts/HTTP errors degrade to `status="unavailable"` without crashing UI or inventing zero. |
| **External Flood & Storm Events** | `gdacs`, `eonet`, `usgs` (`events` + `ingestion`) | Phase 1 ingested records (`list_events`), 72h / 50km lookback | External event existence does NOT verify incidents or auto-trigger alerts. `rejected`, `confirmed`/`suspected` duplicates excluded from score. |
| **Public Flood Incidents** | `incidents` table (`list_public()`) | 12h / 10km lookback (`flood`, `urban_waterlogging`), coarse coordinates | Only `verified`, `corroborated`, and `under_review` contribute; `unverified` and `rejected` always contribute `0.0`. |
| **Satellite Surface-Water Extents** | `SatelliteFloodExtentModel` (`app.satellite`) | HTTP processing engine defaults to `None`; `RESQNET_SATELLITE_PROVIDER=disabled` | Uses stored `SatelliteFloodExtentModel` polygons when explicitly processed; otherwise reports `unavailable` with `is_extent_polygon=false`. Never fabricates inundation polygons or claims live processing is active. |
| **Keyed Gauges / Hydrology / DEM / Slope** | `WEATHER_API_KEY`, `STATIC_MISSING_INPUTS` | Unconfigured (`unconfigured` / `not_implemented`) | `terrain_elevation_dem`, `terrain_slope`, `hydrological_river_network`, and `physical_stream_gauges` stay explicitly listed in every assessment's `missing_inputs` and cap confidence at `0.85`. |
