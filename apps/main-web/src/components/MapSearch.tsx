import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent } from "react";

import {
  buildLocationIndex,
  focusBounds,
  searchLoadedEvents,
  searchLoadedLocations,
  type MapSearchEvent,
  type MapSearchLocation,
} from "../lib/mapSearch";
import type { GeoBounds } from "../lib/regions";
import type { DisasterEvent } from "../lib/types";
import { HazardChip } from "./Badges";
import Icon from "./Icon";

type SearchItem =
  | { type: "location"; result: MapSearchLocation }
  | { type: "event"; result: MapSearchEvent };

const KIND_LABELS: Record<MapSearchLocation["kind"], string> = {
  region: "Region",
  country: "Loaded country",
  place: "Loaded place",
};

/**
 * Search over regions, loaded countries/places, and loaded disaster events.
 * There is no external geocoder: unknown queries return nothing rather than
 * a guessed coordinate.
 */
export default function MapSearch({
  events,
  onSelectRegion,
  onSelectBounds,
  onSelectEvent,
}: {
  events: DisasterEvent[];
  onSelectRegion: (regionId: string) => void;
  onSelectBounds: (bounds: GeoBounds, label: string) => void;
  onSelectEvent: (eventId: string) => void;
}) {
  const index = useMemo(() => buildLocationIndex(events), [events]);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const locations = useMemo(
    () => searchLoadedLocations(index, query, 8),
    [index, query],
  );
  const loadedEvents = useMemo(
    () => searchLoadedEvents(events, query, 5),
    [events, query],
  );
  const items = useMemo<SearchItem[]>(
    () => [
      ...locations.map((result) => ({ type: "location" as const, result })),
      ...loadedEvents.map((result) => ({ type: "event" as const, result })),
    ],
    [loadedEvents, locations],
  );

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handlePointer = (event: PointerEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", handlePointer);
    return () => document.removeEventListener("pointerdown", handlePointer);
  }, [open]);

  const choose = (item: SearchItem | undefined) => {
    if (!item) {
      return;
    }
    if (item.type === "event") {
      onSelectEvent(item.result.eventId);
    } else if (item.result.kind === "region") {
      onSelectRegion(item.result.regionId ?? "global");
    } else if (item.result.bounds) {
      onSelectBounds(
        focusBounds(item.result.bounds),
        item.result.label,
      );
    }
    setQuery("");
    setOpen(false);
    setActiveIndex(0);
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((current) =>
        items.length === 0 ? 0 : (current + 1) % items.length,
      );
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((current) =>
        items.length === 0 ? 0 : (current - 1 + items.length) % items.length,
      );
      return;
    }
    if (event.key === "Enter") {
      if (open && items.length > 0) {
        event.preventDefault();
        choose(items[activeIndex] ?? items[0]);
      }
      return;
    }
    if (event.key === "Escape") {
      setOpen(false);
    }
  };

  const showResults = open && query.trim().length > 0;
  const activeId =
    showResults && items[activeIndex]
      ? `rq-map-search-option-${activeIndex}`
      : undefined;
  const locationCount = locations.length;

  return (
    <div
      className="rq-map-search"
      ref={containerRef}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
          setOpen(false);
        }
      }}
    >
      <form
        role="search"
        className="rq-map-search-field"
        onSubmit={(event) => {
          event.preventDefault();
          choose(items[activeIndex] ?? items[0]);
        }}
      >
        <Icon name="search" size={14} />
        <input
          type="text"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
          }}
          onFocus={() => {
            if (query.trim()) {
              setOpen(true);
            }
          }}
          onKeyDown={handleKeyDown}
          placeholder="Search loaded country, place, region or event"
          aria-label="Search loaded map country, place, region, or disaster event"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={showResults}
          aria-controls="rq-map-search-results"
          aria-activedescendant={activeId}
          autoComplete="off"
          spellCheck={false}
        />
        {query ? (
          <button
            type="button"
            className="rq-icon-button rq-map-search-clear"
            onClick={() => {
              setQuery("");
              setOpen(false);
            }}
            aria-label="Clear map search"
          >
            <Icon name="close" size={13} />
          </button>
        ) : null}
      </form>
      <p className="rq-map-search-scope">
        Loaded records only · no external geocoder
      </p>

      {showResults ? (
        <div className="rq-map-search-pop" id="rq-map-search-results">
          {items.length === 0 ? (
            <p className="rq-map-search-empty" role="status">
              No loaded region, country, place, or event matches “{query}”.
              This search never guesses a location outside the loaded records.
            </p>
          ) : (
            <ul role="listbox" aria-label="Map search results">
              {locationCount > 0 ? (
                <li className="rq-map-search-group" role="presentation">
                  Regions and loaded places
                </li>
              ) : null}
              {locations.map((result, index) => {
                const optionIndex = index;
                return (
                  <li
                    key={result.id}
                    id={`rq-map-search-option-${optionIndex}`}
                    role="option"
                    aria-selected={activeIndex === optionIndex}
                    className={`rq-map-search-option${
                      activeIndex === optionIndex ? " is-active" : ""
                    }`}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => choose({ type: "location", result })}
                    onMouseEnter={() => setActiveIndex(optionIndex)}
                  >
                    <span className="rq-map-search-kind">
                      {KIND_LABELS[result.kind]}
                    </span>
                    <span className="rq-map-search-label">{result.label}</span>
                    <span className="rq-map-search-detail">
                      {result.detail}
                    </span>
                  </li>
                );
              })}
              {loadedEvents.length > 0 ? (
                <li className="rq-map-search-group" role="presentation">
                  Disaster events
                </li>
              ) : null}
              {loadedEvents.map((result, index) => {
                const optionIndex = locationCount + index;
                return (
                  <li
                    key={result.id}
                    id={`rq-map-search-option-${optionIndex}`}
                    role="option"
                    aria-selected={activeIndex === optionIndex}
                    className={`rq-map-search-option${
                      activeIndex === optionIndex ? " is-active" : ""
                    }`}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => choose({ type: "event", result })}
                    onMouseEnter={() => setActiveIndex(optionIndex)}
                  >
                    <span className="rq-map-search-kind is-event">Event</span>
                    <span className="rq-map-search-label">{result.label}</span>
                    <span className="rq-map-search-detail">
                      <HazardChip
                        hazard={result.hazard}
                        label={result.hazardLabel}
                      />
                      {result.detail}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}
