import type { AnalyticsRangePreset } from "../lib/analytics";

const PRESETS: Array<{ value: AnalyticsRangePreset; label: string }> = [
  { value: "all", label: "All loaded records" },
  { value: "24h", label: "Last 24 hours" },
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "90d", label: "Last 90 days" },
  { value: "365d", label: "Last 365 days" },
  { value: "custom", label: "Custom UTC dates" },
];

/**
 * Shared date-range control for the analytics and reporting workspaces.
 * Custom dates are interpreted as whole UTC days; the range is never expanded
 * to a nearby timezone boundary.
 */
export default function TimeWindowControls({
  preset,
  customFrom,
  customTo,
  invalid,
  label = "Date range",
  onPresetChange,
  onFromChange,
  onToChange,
}: {
  preset: AnalyticsRangePreset;
  customFrom: string;
  customTo: string;
  invalid: boolean;
  label?: string;
  onPresetChange: (preset: AnalyticsRangePreset) => void;
  onFromChange: (value: string) => void;
  onToChange: (value: string) => void;
}) {
  return (
    <div className="rq-window-controls" role="group" aria-label={label}>
      <label className="rq-field">
        <span className="rq-field-label">{label}</span>
        <select
          value={preset}
          onChange={(event) =>
            onPresetChange(event.target.value as AnalyticsRangePreset)
          }
        >
          {PRESETS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      {preset === "custom" ? (
        <>
          <label className="rq-field">
            <span className="rq-field-label">From (UTC)</span>
            <input
              type="date"
              value={customFrom}
              onChange={(event) => onFromChange(event.target.value)}
            />
          </label>
          <label className="rq-field">
            <span className="rq-field-label">To (UTC)</span>
            <input
              type="date"
              value={customTo}
              onChange={(event) => onToChange(event.target.value)}
            />
          </label>
        </>
      ) : null}
      {invalid ? (
        <p className="rq-window-error" role="alert">
          The end date is before the start date. Adjust the range before
          comparing records.
        </p>
      ) : null}
    </div>
  );
}
