import { displayLabel, shortId } from "./rescueState";
import type { Incident, TimelineEvent } from "./types";

export function formatTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(new Date(value));
}

export function formatTimestamp(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZone: "UTC",
    timeZoneName: "short",
  }).format(new Date(value));
}

export function formatCoordinates(location: Incident["location"]): string {
  if (location.latitude === null || location.longitude === null) {
    return "Coordinates not provided";
  }
  return (
    location.latitude.toFixed(6) +
    ", " +
    location.longitude.toFixed(6) +
    " (WGS84)"
  );
}

export function describeEvent(action: string): string {
  switch (action) {
    case "incident.created":
      return "Incident reported";
    case "incident.verification_changed":
      return "Verification changed";
    case "incident.observed_status_changed":
      return "Observed status changed";
    case "rescue_task.created":
      return "Rescue task created";
    case "rescue_task.assigned":
      return "Team assigned";
    case "rescue_task.status_changed":
      return "Task status changed";
    default:
      return displayLabel(action);
  }
}

export function eventDetailLines(event: TimelineEvent): string[] {
  const lines: string[] = [];
  if (event.action === "rescue_task.assigned") {
    const assignedTeam =
      event.team_name ??
      (event.details.to_team_id ? shortId(event.details.to_team_id) : null);
    if (assignedTeam) {
      lines.push("Team: " + assignedTeam);
    }
    const previousTeam =
      event.previous_team_name ??
      (event.details.from_team_id ? shortId(event.details.from_team_id) : null);
    if (previousTeam) {
      lines.push("Previous team: " + previousTeam);
    }
  } else if (event.details.from && event.details.to) {
    lines.push(
      displayLabel(event.details.from) + " → " + displayLabel(event.details.to),
    );
  } else if (event.details.status) {
    lines.push("Initial state: " + displayLabel(event.details.status));
  }
  if (event.details.coordinates) {
    lines.push("Coordinates: " + event.details.coordinates);
  }
  return lines;
}
