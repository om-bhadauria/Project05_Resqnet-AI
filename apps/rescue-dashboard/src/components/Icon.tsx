const PATHS: Record<string, string> = {
  pulse: "M3 12h4l2.5-6 4 12 2.5-6H21",
  alert:
    "M12 3 2.7 20h18.6L12 3Zm0 5.5v5.2M12 17.2h.01",
  team:
    "M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm8 0a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5ZM2.5 20a5.5 5.5 0 0 1 11 0M14 15.4a4.6 4.6 0 0 1 7.5 3.6",
  task: "M9 5h10M9 12h10M9 19h10M4 5l1.4 1.4L7.8 4M4 12l1.4 1.4L7.8 11M4 19l1.4 1.4L7.8 18",
  hospital:
    "M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16M9 21v-4h6v4M12 7v6M9 10h6M2 21h20",
  shelter:
    "M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6",
  map: "M9 3 3 5v16l6-2 6 2 6-2V3l-6 2-6-2Zm0 0v16M15 5v16",
  layers: "M12 3 3 8l9 5 9-5-9-5ZM3 12l9 5 9-5M3 16l9 5 9-5",
  refresh: "M20 6v5h-5M4 18v-5h5M5.5 9a7 7 0 0 1 11.7-2.6L20 11M4 13l2.8 4.6A7 7 0 0 0 18.5 15",
  logout: "M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 8l-4 4 4 4M6 12h10",
  route: "M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm12-10a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM7.5 15c3 0 3-5 4.5-5s1.5 5 4.5 5",
  road: "M8 3 5 21M16 3l3 18M12 4v3M12 11v3M12 18v3",
  verified: "m12 2 2.6 2.1 3.3-.2.9 3.2 2.7 1.9-1.5 3 1.5 3-2.7 1.9-.9 3.2-3.3-.2L12 22l-2.6-2.1-3.3.2-.9-3.2L2.5 15l1.5-3-1.5-3 2.7-1.9.9-3.2 3.3.2L12 2Zm-3 10 2.1 2.1L15.5 10",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-13v5l3 2",
  location: "M12 21s7-5.4 7-11a7 7 0 1 0-14 0c0 5.6 7 11 7 11Zm0-8.2a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6Z",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-5a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 2v3M12 19v3M2 12h3M19 12h3",
  shield: "M12 3 4 6v6c0 5 3.4 8.3 8 9 4.6-.7 8-4 8-9V6l-8-3Zm-3 9 2 2 4-4",
  radio: "M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm5.7-7.7a8 8 0 0 1 0 11.4M6.3 6.3a8 8 0 0 0 0 11.4M15.5 8.5a5 5 0 0 1 0 7M8.5 8.5a5 5 0 0 0 0 7",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14Zm5-2 5 5",
  warning: "M12 3 2.7 20h18.6L12 3Zm0 5.5v5.2M12 17.2h.01",
  close: "M5 5l14 14M19 5 5 19",
  chevron: "m9 6 6 6-6 6",
  sidebar: "M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2zm5 16V4",
  external: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
  filter: "M22 3H2l8 9.46V19l4 2v-8.54L22 3z",
  calendar: "M19 4H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zM16 2v4M8 2v4M3 10h18",
  check: "M20 6 9 17l-5-5",
  user: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
  arrowLeft: "M19 12H5M12 19l-7-7 7-7",
  history: "M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8M3 3v5h5",
  eye: "M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  sort: "M3 6h18M6 12h12m-9 6h6",
  fileText: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M16 13H8M16 17H8M10 9H8",
  activity: "M22 12h-4l-3 9L9 3l-3 9H2",
  "map-pin": "M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z M12 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  bell: "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9 M13.73 21a2 2 0 0 1-3.46 0",
  send: "m22 2-7 20-4-9-9-4Z M22 2 11 13",
};

export function Icon({
  name,
  size = 18,
  className,
}: {
  name: keyof typeof PATHS | string;
  size?: number;
  className?: string;
}) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={PATHS[name] ?? PATHS.pulse} />
    </svg>
  );
}
