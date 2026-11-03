import type { TrendBucket, TrendGranularity } from "../../lib/analytics";

const GRANULARITY_LABEL: Record<TrendGranularity, string> = {
  day: "daily",
  week: "weekly",
  month: "monthly",
  year: "yearly",
};

const VIEW_WIDTH = 720;
const VIEW_HEIGHT = 180;
const MARGIN = { top: 12, right: 8, bottom: 30, left: 30 };

/**
 * SVG column chart for an event-time series. No smoothing or trend line is
 * drawn: each column is the exact count for that bucket.
 */
export default function TrendChart({
  title,
  description,
  buckets,
  granularity,
  undated,
  emptyMessage,
}: {
  title: string;
  description: string;
  buckets: TrendBucket[];
  granularity: TrendGranularity;
  undated: number;
  emptyMessage: string;
}) {
  const max = Math.max(1, ...buckets.map((bucket) => bucket.count));
  const plotWidth = VIEW_WIDTH - MARGIN.left - MARGIN.right;
  const plotHeight = VIEW_HEIGHT - MARGIN.top - MARGIN.bottom;
  const step = buckets.length > 0 ? plotWidth / buckets.length : plotWidth;
  const barWidth = Math.max(1, Math.min(28, step * 0.64));
  const labelEvery = Math.max(1, Math.ceil(buckets.length / 7));

  return (
    <figure className="rq-chart-card rq-chart-card--trend">
      <figcaption className="rq-chart-head">
        <h3>{title}</h3>
        <p>{description}</p>
      </figcaption>
      {buckets.length === 0 ? (
        <p className="rq-chart-empty">{emptyMessage}</p>
      ) : (
        <>
          <div className="rq-trend-wrap">
            <svg
              viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
              role="img"
              aria-label={`${title}: ${buckets.length} ${GRANULARITY_LABEL[granularity]} buckets`}
            >
              <title>{title}</title>
              {[0, 0.5, 1].map((fraction) => {
                const y = MARGIN.top + plotHeight * (1 - fraction);
                return (
                  <g key={fraction}>
                    <line
                      className="rq-trend-grid"
                      x1={MARGIN.left}
                      x2={VIEW_WIDTH - MARGIN.right}
                      y1={y}
                      y2={y}
                    />
                    <text
                      className="rq-trend-axis"
                      x={MARGIN.left - 6}
                      y={y + 3}
                      textAnchor="end"
                    >
                      {Math.round(max * fraction)}
                    </text>
                  </g>
                );
              })}
              {buckets.map((bucket, index) => {
                const height = (bucket.count / max) * plotHeight;
                const x =
                  MARGIN.left + step * index + (step - barWidth) / 2;
                const y = MARGIN.top + plotHeight - height;
                return (
                  <g key={bucket.key}>
                    <rect
                      className="rq-trend-bar"
                      x={x}
                      y={y}
                      width={barWidth}
                      height={Math.max(height, bucket.count > 0 ? 2 : 0)}
                    >
                      <title>
                        {bucket.label}: {bucket.count}
                      </title>
                    </rect>
                    {index % labelEvery === 0 ? (
                      <text
                        className="rq-trend-axis"
                        x={x + barWidth / 2}
                        y={VIEW_HEIGHT - 10}
                        textAnchor="middle"
                      >
                        {bucket.label}
                      </text>
                    ) : null}
                  </g>
                );
              })}
              <line
                className="rq-trend-baseline"
                x1={MARGIN.left}
                x2={VIEW_WIDTH - MARGIN.right}
                y1={MARGIN.top + plotHeight}
                y2={MARGIN.top + plotHeight}
              />
            </svg>
          </div>
          <p className="rq-chart-foot">
            {buckets.length} {GRANULARITY_LABEL[granularity]} bucket
            {buckets.length === 1 ? "" : "s"} · zero-count buckets shown
            {undated > 0
              ? ` · ${undated} record${undated === 1 ? "" : "s"} without a usable time`
              : ""}
          </p>
          <details className="rq-trend-values">
            <summary>Show bucket values</summary>
            <ul>
              {buckets.map((bucket) => (
                <li key={bucket.key}>
                  <span>{bucket.label}</span>
                  <span>{bucket.count}</span>
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
    </figure>
  );
}
