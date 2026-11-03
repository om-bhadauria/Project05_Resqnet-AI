import {
  OFFLINE_NOTICE,
  SHOWCASE_BANNER,
  type ConnectionMode,
} from "../lib/showcase";
import StatePanel from "./StatePanel";

export default function ConnectionPanel({
  mode,
  connection,
  detail,
  onRetry,
}: {
  mode: "live" | "showcase";
  connection: ConnectionMode;
  detail: string | null;
  onRetry: () => void;
}) {
  if (mode === "showcase") {
    return (
      <StatePanel
        kind="offline"
        title="Offline showcase mode"
        message={SHOWCASE_BANNER}
        detail="Every module remains visible. Overview, Global Disaster Map, Disaster Events, and Data Sources are the primary pages; the B1 geospatial workspace remains reachable only as a compatibility route."
      />
    );
  }

  if (connection === "offline") {
    return (
      <StatePanel
        kind="offline"
        title="Live disaster data is unavailable"
        message={OFFLINE_NOTICE}
        detail={
          detail
            ? `Backend detail: ${detail}`
            : "Start the FastAPI backend, confirm VITE_API_BASE_URL, then retry."
        }
        action={
          <button type="button" className="rq-button" onClick={onRetry}>
            Retry connection
          </button>
        }
      />
    );
  }

  return null;
}
