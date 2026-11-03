import { useState } from "react";

import {
  buildGoogleNewsUrl,
  buildGoogleSearchUrl,
  copyTextToClipboard,
  eventReportText,
  eventReportUrl,
  officialSourceLinks,
  primarySource,
  shareEventRecord,
} from "../lib/eventDetail";
import { hasCoordinates } from "../lib/format";
import type { DisasterEvent } from "../lib/types";
import Icon from "./Icon";

type FeedbackTone = "idle" | "good" | "bad";

interface Feedback {
  tone: FeedbackTone;
  message: string;
}

const IDLE_FEEDBACK: Feedback = { tone: "idle", message: "" };

function currentReportUrl(eventId: string): string {
  if (typeof window === "undefined") {
    return eventReportUrl(eventId);
  }
  return eventReportUrl(eventId, {
    origin: window.location.origin,
    pathname: window.location.pathname,
  });
}

function coordinateText(event: DisasterEvent): string | null {
  const { latitude, longitude } = event.location;
  if (
    typeof latitude !== "number" ||
    typeof longitude !== "number" ||
    !hasCoordinates(latitude, longitude)
  ) {
    return null;
  }
  return `${latitude.toFixed(4)}, ${longitude.toFixed(4)}`;
}

export default function EventDetailActions({
  event,
}: {
  event: DisasterEvent;
}) {
  const [feedback, setFeedback] = useState<Feedback>(IDLE_FEEDBACK);
  const primary = primarySource(event);
  const official = primary ? officialSourceLinks(primary).links[0] ?? null : null;
  const coordinates = coordinateText(event);

  const copy = async (label: string, text: string) => {
    const copied = await copyTextToClipboard(text);
    setFeedback(
      copied
        ? { tone: "good", message: `${label} copied to the clipboard.` }
        : {
            tone: "bad",
            message: `${label} could not be copied. Select the text manually.`,
          },
    );
  };

  const share = async () => {
    const url = currentReportUrl(event.id);
    const outcome = await shareEventRecord(
      {
        title: event.title,
        text: eventReportText(event, url),
        url,
      },
      {
        share:
          typeof navigator !== "undefined" &&
          typeof navigator.share === "function"
            ? (payload) => navigator.share(payload)
            : undefined,
        copy: copyTextToClipboard,
      },
    );
    if (outcome === "shared") {
      setFeedback({ tone: "good", message: "Event report shared." });
    } else if (outcome === "copied") {
      setFeedback({
        tone: "good",
        message:
          "Sharing is not available here; the report was copied to the clipboard.",
      });
    } else if (outcome === "failed") {
      setFeedback({
        tone: "bad",
        message: "The report could not be shared or copied.",
      });
    } else {
      setFeedback(IDLE_FEEDBACK);
    }
  };

  return (
    <section className="rq-detail-actions" aria-label="Event actions">
      <div className="rq-detail-action-row">
        <a
          className="rq-detail-action"
          href={buildGoogleSearchUrl(event)}
          target="_blank"
          rel="noopener noreferrer"
          title="Search the web for this event. Results are not verified official information."
        >
          <Icon name="search" size={14} />
          Search on Google
        </a>
        <a
          className="rq-detail-action"
          href={buildGoogleNewsUrl(event)}
          target="_blank"
          rel="noopener noreferrer"
          title="Open an external Google News search for this event. Headlines are not verified official information."
        >
          <Icon name="external" size={14} />
          Related news
        </a>
        {official ? (
          <a
            className="rq-detail-action"
            href={official.url}
            target="_blank"
            rel="noopener noreferrer"
            title="Open the provider's own record in a new tab."
          >
            <Icon name="external" size={14} />
            View official source
          </a>
        ) : (
          <span className="rq-detail-action rq-detail-action--unavailable">
            <Icon name="info" size={14} />
            Official source link unavailable
          </span>
        )}
        <button
          type="button"
          className="rq-detail-action"
          onClick={() => {
            void copy("Report link", currentReportUrl(event.id));
          }}
        >
          <Icon name="copy" size={14} />
          Copy report link
        </button>
        <button
          type="button"
          className="rq-detail-action"
          onClick={() => {
            void copy(
              "Event details",
              eventReportText(event, currentReportUrl(event.id)),
            );
          }}
        >
          <Icon name="copy" size={14} />
          Copy event details
        </button>
        {coordinates ? (
          <button
            type="button"
            className="rq-detail-action"
            onClick={() => {
              void copy("Coordinates", coordinates);
            }}
            title="Copy provider coordinates in WGS84 decimal degrees."
          >
            <Icon name="pin" size={14} />
            Copy coordinates
          </button>
        ) : null}
        <button
          type="button"
          className="rq-detail-action"
          onClick={() => {
            void share();
          }}
        >
          <Icon name="share" size={14} />
          Share
        </button>
      </div>
      <p className="rq-detail-action-note">
        Search and news open external Google pages in a new tab. They are not
        verified official information or a RESQNET assessment.
      </p>
      <p
        className="rq-copy-feedback"
        data-tone={feedback.tone}
        role="status"
        aria-live="polite"
      >
        {feedback.message}
      </p>
    </section>
  );
}
