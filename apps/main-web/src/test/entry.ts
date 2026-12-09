/**
 * Test entry point. esbuild bundles this file (including React) so the Node
 * test runner can exercise real TypeScript modules and render components to
 * static markup without a DOM or a second React instance.
 *
 * Pages that mount Leaflet are intentionally excluded: Leaflet touches
 * `window` at import time. Map interaction is verified in a real browser.
 */

import { createElement } from "react";
import ReactDOMServer from "react-dom/server";

export { createElement };
export const renderToStaticMarkup = ReactDOMServer.renderToStaticMarkup;

export * as nav from "../lib/nav";
export * as router from "../lib/router";
export * as format from "../lib/format";
export * as viewModel from "../lib/viewModel";
export * as showcase from "../lib/showcase";
export * as refresh from "../lib/refresh";
export * as operatorSession from "../lib/operatorSession";
export * as api from "../lib/api";
export * as eventDetail from "../lib/eventDetail";
export * as hazards from "../lib/hazards";
export * as mapBounds from "../lib/mapBounds";
export * as regions from "../lib/regions";
export * as clusters from "../lib/clusters";
export * as mapSearch from "../lib/mapSearch";
export * as geospatial from "../lib/geospatial";
export * as geospatialStyle from "../lib/geospatialStyle";
export * as overview from "../lib/overview";
export * as weather from "../lib/weather";
export * as hazardMonitoring from "../lib/hazardMonitoring";
export * as analytics from "../lib/analytics";
export * as reports from "../lib/reports";
export * as riskAnalysis from "../lib/riskAnalysis";
export * as floodIntelligence from "../lib/floodIntelligence";
export * as incidentConsole from "../lib/incidentConsole";
export * as publicIncidents from "../lib/publicIncidents";
export * as safeRouting from "../lib/safeRouting";
export * as hospitals from "../lib/hospitals";
export * as shelters from "../lib/shelters";
export * as resources from "../lib/resources";
export * as pageStates from "../lib/pageStates";
export * as globeContract from "../globe-module/contract";
export * as globeMapping from "../globe-module/mapping";
export * as globeWebgl from "../globe-module/webgl";
export * as globeBridge from "../globe-module/bridge";
export * as globeWindowTransport from "../globe-module/windowTransport";

export { default as AppShell } from "../components/AppShell";
export { default as Icon } from "../components/Icon";
export { default as StatePanel } from "../components/StatePanel";
export { default as ConnectionPanel } from "../components/ConnectionPanel";
export { default as EventRow } from "../components/EventRow";
export { default as EventDetail } from "../components/EventDetail";
export { default as EventDetailActions } from "../components/EventDetailActions";
export { default as EventUnavailable } from "../components/EventUnavailable";
export { default as DataSourceCard } from "../components/DataSourceCard";
export { default as RefreshPanel } from "../components/RefreshPanel";
export { default as OperatorPage } from "../pages/OperatorPage";
export { AppDataProvider } from "../data/AppDataContext";
export { OperatorSessionProvider } from "../data/OperatorSessionContext";
export { default as MapLayers } from "../components/MapLayers";
export { default as MapLegend } from "../components/MapLegend";
export { default as MapSearch } from "../components/MapSearch";
export { default as MapDetailPanel } from "../components/MapDetailPanel";
export { default as NearbyEvents } from "../components/NearbyEvents";
export { default as DistributionChart } from "../components/charts/DistributionChart";
export { default as TrendChart } from "../components/charts/TrendChart";
export { default as TimeWindowControls } from "../components/TimeWindowControls";
export * as badges from "../components/Badges";
