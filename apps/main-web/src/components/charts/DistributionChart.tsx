import type { DistributionEntry } from "../../lib/analytics";

/**
 * Horizontal bar chart for a counted distribution.
 *
 * The bar is decorative; the label, absolute count, and share are always
 * rendered as text so the chart is readable without colour or width.
 */
export default function DistributionChart({
  title,
  description,
  entries,
  emptyMessage,
  denominatorLabel,
}: {
  title: string;
  description: string;
  entries: DistributionEntry[];
  emptyMessage: string;
  denominatorLabel: string;
}) {
  const total = entries.reduce((sum, entry) => sum + entry.count, 0);

  return (
    <figure className="rq-chart-card">
      <figcaption className="rq-chart-head">
        <h3>{title}</h3>
        <p>{description}</p>
      </figcaption>
      {total === 0 ? (
        <p className="rq-chart-empty">{emptyMessage}</p>
      ) : (
        <>
          <ul className="rq-distribution" aria-label={title}>
            {entries.map((entry) => (
              <li key={entry.key}>
                <span className="rq-distribution-label">{entry.label}</span>
                <span className="rq-distribution-track" aria-hidden="true">
                  <span
                    className="rq-distribution-fill"
                    style={{
                      width: `${
                        entry.count > 0
                          ? Math.max(entry.share * 100, 1.5)
                          : 0
                      }%`,
                    }}
                  />
                </span>
                <span className="rq-distribution-value">{entry.count}</span>
                <span className="rq-distribution-share">
                  {Math.round(entry.share * 100)}%
                </span>
              </li>
            ))}
          </ul>
          <p className="rq-chart-foot">{denominatorLabel}</p>
        </>
      )}
    </figure>
  );
}
