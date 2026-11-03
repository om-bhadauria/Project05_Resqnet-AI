/**
 * Hash routing keeps deep links working from any static host, including a
 * plain file server, without a server-side rewrite rule. Paths are still
 * clean (`#/events?q=flood`) and the router is pure so it can be tested
 * without a DOM.
 */

import { isPagePath, PAGE_TITLES } from "./nav";

export interface Route {
  path: string;
  query: URLSearchParams;
  isKnown: boolean;
}

export function parseHash(hash: string): Route {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  const trimmed = raw.trim();
  if (!trimmed || trimmed === "/") {
    return { path: "/overview", query: new URLSearchParams(), isKnown: true };
  }
  const questionIndex = trimmed.indexOf("?");
  const pathPart = questionIndex >= 0 ? trimmed.slice(0, questionIndex) : trimmed;
  const queryPart = questionIndex >= 0 ? trimmed.slice(questionIndex + 1) : "";
  const path = pathPart.startsWith("/") ? pathPart : `/${pathPart}`;
  return {
    path,
    query: new URLSearchParams(queryPart),
    isKnown: isPagePath(path),
  };
}

export function toHref(path: string, query?: URLSearchParams): string {
  const serialized = query?.toString();
  return `#${path}${serialized ? `?${serialized}` : ""}`;
}

export function documentTitle(path: string): string {
  if (isPagePath(path)) {
    return `${PAGE_TITLES[path]} · RESQNET-AI`;
  }
  return "Page not found · RESQNET-AI";
}
