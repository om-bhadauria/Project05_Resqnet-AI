import type { ReactNode, SVGProps } from "react";

import type { IconName } from "../lib/nav";

/**
 * One consistent 24px stroke icon set. Icons are decorative next to a text
 * label, so they are hidden from assistive technology unless a caller
 * provides an explicit aria-label.
 */

const PATHS: Record<IconName, ReactNode> = {
  overview: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1" />
    </>
  ),
  map: (
    <>
      <path d="M9 4 3.8 5.8v14L9 18l6 2 5.2-1.8v-14L15 6 9 4Z" />
      <path d="M9 4v14M15 6v14" />
    </>
  ),
  activity: <path d="M3 12h4l2.2-6 3.6 12L15 12h6" />,
  weather: (
    <>
      <path d="M7 16.5a4 4 0 0 1-.4-8A5.5 5.5 0 0 1 17.2 10a3.3 3.3 0 0 1 .3 6.5H7Z" />
      <path d="M9 20v-1.5M13 20v-1.5M17 20v-1.5" />
    </>
  ),
  cyclone: (
    <>
      <path d="M12 12c2.8-2.6 7.6-1.2 8 2.4.4 3.6-3.4 5.6-6.4 4.4" />
      <path d="M12 12C9.2 9.4 4.4 10.8 4 14.4 3.6 18 7.4 20 10.4 18.8" />
      <circle cx="12" cy="12" r="2.2" />
      <path d="M14.2 10.2C15 6.2 13 3.6 10.2 4" />
    </>
  ),
  earthquake: (
    <>
      <path d="M2.5 12h3L8 7l3.2 10L14 9l2 3h5.5" />
      <path d="M8 3.5 6.5 6M17 20l1.6-2.5" opacity="0.55" />
    </>
  ),
  flood: (
    <>
      <path d="M2.5 8.5c2 0 2 1.6 4 1.6s2-1.6 4-1.6 2 1.6 4 1.6 2-1.6 4-1.6 2 1.6 3 1.6" />
      <path d="M2.5 13c2 0 2 1.6 4 1.6s2-1.6 4-1.6 2 1.6 4 1.6 2-1.6 4-1.6 2 1.6 3 1.6" />
      <path d="M2.5 17.5c2 0 2 1.6 4 1.6s2-1.6 4-1.6 2 1.6 4 1.6 2-1.6 4-1.6 2 1.6 3 1.6" opacity="0.6" />
    </>
  ),
  wildfire: (
    <>
      <path d="M12 21c3.9 0 6.5-2.6 6.5-6.1 0-2.4-1.2-4.4-3-6.2-.5 1.6-1.4 2.6-2.2 3.1.2-3.1-1.4-6-4.3-8.3.2 3.4-3.5 5.6-3.5 9.7C5.5 17.8 8.2 21 12 21Z" />
      <path d="M12 21c1.7 0 2.8-1.3 2.8-2.9 0-1.6-1.3-2.7-2.8-4.3-1.5 1.6-2.8 2.7-2.8 4.3 0 1.6 1.1 2.9 2.8 2.9Z" opacity="0.6" />
    </>
  ),
  satellite: (
    <>
      <path d="m9.5 6.5 8 8-3 3-8-8 3-3Z" />
      <path d="M6.5 3.5 3.5 6.5l3 3 3-3-3-3ZM17.5 14.5l-3 3 3 3 3-3-3-3Z" />
      <path d="M4 20c3.5 0 6-2.5 6-6" opacity="0.7" />
    </>
  ),
  ai: (
    <>
      <rect x="7" y="7" width="10" height="10" rx="2" />
      <path d="M9.5 2.5v3M14.5 2.5v3M9.5 18.5v3M14.5 18.5v3M2.5 9.5h3M2.5 14.5h3M18.5 9.5h3M18.5 14.5h3" />
      <path d="M10 10h4v4h-4z" opacity="0.5" />
    </>
  ),
  incident: (
    <>
      <path d="M7 3.5h7l4 4v13H7a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 7 3.5Z" />
      <path d="M14 3.5v4h4" />
      <path d="M10 12.5h5M10 16h3.5" />
    </>
  ),
  teams: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3.5 20a5.5 5.5 0 0 1 11 0" />
      <path d="M15.5 5.6a3 3 0 0 1 0 5.8M17 14.4A5.5 5.5 0 0 1 20.5 20" opacity="0.7" />
    </>
  ),
  route: (
    <>
      <circle cx="6" cy="6" r="2.5" />
      <circle cx="18" cy="18" r="2.5" />
      <path d="M8.5 6H14a4 4 0 0 1 0 8h-4a4 4 0 0 0 0 8h0" opacity="0" />
      <path d="M6 8.5V14a4 4 0 0 0 4 4h5.5" />
    </>
  ),
  hospital: (
    <>
      <path d="M4.5 21V8.5L12 3l7.5 5.5V21H4.5Z" />
      <path d="M12 8.5v7M8.5 12h7" />
    </>
  ),
  shelter: (
    <>
      <path d="M3.5 11 12 4l8.5 7" />
      <path d="M5.5 9.5V20h13V9.5" />
      <path d="M10 20v-5h4v5" />
    </>
  ),
  resources: (
    <>
      <path d="M3.5 8 12 3.5 20.5 8v8L12 20.5 3.5 16V8Z" />
      <path d="M3.5 8 12 12.5 20.5 8M12 12.5v8" />
    </>
  ),
  analytics: (
    <>
      <path d="M3.5 20.5h17" />
      <path d="M6.5 20V13M11 20V8.5M15.5 20v-4.5M20 20V4.5" />
    </>
  ),
  reports: (
    <>
      <path d="M6.5 3.5h8l4 4v13h-12v-17Z" />
      <path d="M14.5 3.5v4h4M9.5 11h6M9.5 14.5h6M9.5 18h3.5" />
    </>
  ),
  database: (
    <>
      <ellipse cx="12" cy="5.5" rx="7.5" ry="2.8" />
      <path d="M4.5 5.5v13c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-13" />
      <path d="M4.5 12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8" />
    </>
  ),
  audit: (
    <>
      <path d="M12 3 5 5.8v5.4c0 4.3 2.9 8.2 7 9.8 4.1-1.6 7-5.5 7-9.8V5.8L12 3Z" />
      <path d="m9 12 2.2 2.2L15.5 10" />
    </>
  ),
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="m15.5 15.5 5 5" />
    </>
  ),
  menu: <path d="M3.5 6.5h17M3.5 12h17M3.5 17.5h17" />,
  close: <path d="m5 5 14 14M19 5 5 19" />,
  refresh: (
    <>
      <path d="M20 11a8 8 0 1 0-2.3 6.6" />
      <path d="M20 4.5V11h-6.5" />
    </>
  ),
  external: (
    <>
      <path d="M13 4.5h6.5V11" />
      <path d="M19.5 4.5 10 14" />
      <path d="M18 14v5.5H4.5V6H10" />
    </>
  ),
  layers: (
    <>
      <path d="m12 3.5 8.5 4.5L12 12.5 3.5 8 12 3.5Z" />
      <path d="m3.5 12.5 8.5 4.5 8.5-4.5M3.5 16.5 12 21l8.5-4.5" opacity="0.65" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7v5.4l3.4 2" />
    </>
  ),
  pin: (
    <>
      <path d="M12 21s6.5-6.1 6.5-11a6.5 6.5 0 1 0-13 0C5.5 14.9 12 21 12 21Z" />
      <circle cx="12" cy="10" r="2.4" />
    </>
  ),
  alert: (
    <>
      <path d="M12 4 2.8 20h18.4L12 4Z" />
      <path d="M12 9.5V14M12 17.2v.1" />
    </>
  ),
  check: <path d="m4.5 12.5 5 5 10-11" />,
  info: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5.5M12 7.6v.1" />
    </>
  ),
  chevron: <path d="m6.5 9.5 5.5 5 5.5-5" />,
  "panel-left": (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
      <path d="M9.5 4.5v15" />
    </>
  ),
  copy: (
    <>
      <rect x="8.5" y="8.5" width="11" height="11" rx="2" />
      <path d="M15.5 8.5v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3" />
    </>
  ),
  share: (
    <>
      <circle cx="6" cy="12" r="2.5" />
      <circle cx="18" cy="6" r="2.5" />
      <circle cx="18" cy="18" r="2.5" />
      <path d="m8.2 10.8 7.6-3.6M8.2 13.2l7.6 3.6" />
    </>
  ),
  key: (
    <>
      <circle cx="8" cy="15.5" r="4" />
      <path d="m11 12.5 8.5-8.5M16.5 7l2.5 2.5M14 9.5l2.5 2.5" />
    </>
  ),
  logout: (
    <>
      <path d="M14.5 4.5H6A1.5 1.5 0 0 0 4.5 6v12A1.5 1.5 0 0 0 6 19.5h8.5" />
      <path d="M15 8.5 18.5 12 15 15.5M9.5 12h8.5" />
    </>
  ),
};

export interface IconProps extends Omit<SVGProps<SVGSVGElement>, "name"> {
  name: IconName;
  size?: number;
}

export default function Icon({ name, size = 18, ...rest }: IconProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={rest["aria-label"] ? undefined : true}
      focusable="false"
      {...rest}
    >
      {PATHS[name]}
    </svg>
  );
}
