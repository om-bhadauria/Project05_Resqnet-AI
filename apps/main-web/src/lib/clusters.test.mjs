import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "../test/harness.mjs";
import { makeEvent } from "../test/fixtures.mjs";

const ui = await loadTestModule();
const { clusters, viewModel } = ui;

const events = [
  makeEvent({
    id: "evt-a",
    freshness: "current",
    location: { label: "Alpha", latitude: 0, longitude: 0 },
  }),
  makeEvent({
    id: "evt-b",
    freshness: "stale",
    location: { label: "Beta", latitude: 0.05, longitude: 0.05 },
  }),
  makeEvent({
    id: "evt-c",
    freshness: "unknown",
    location: { label: "Gamma", latitude: -0.05, longitude: 0.05 },
  }),
  makeEvent({
    id: "evt-d",
    freshness: "current",
    location: { label: "Delta", latitude: 40, longitude: 100 },
  }),
];
const markers = viewModel.buildMarkers(events);
const index = clusters.createClusterIndex(markers);

test("every loaded marker is accounted for at every zoom level", () => {
  for (const zoom of [0, 1, 2, 5, 10, 14, 15]) {
    const points = clusters.clusterMapPoints(index, markers, zoom);
    assert.equal(
      clusters.countMapPointEvents(points),
      markers.length,
      `zoom ${zoom} must not drop or duplicate records`,
    );
    assert.equal(
      new Set(points.map((point) => point.key)).size,
      points.length,
      `zoom ${zoom} must not draw duplicate keys`,
    );
  }
});

test("close records form a cluster whose count equals its leaves", () => {
  const points = clusters.clusterMapPoints(index, markers, 0);
  const clustered = points.find(
    (point) =>
      point.kind === "cluster" &&
      clusters.clusterLeafIds(index, point.clusterId).includes("evt-a"),
  );
  assert.ok(clustered, "nearby records should be clustered at world zoom");
  const leafIds = clusters.clusterLeafIds(index, clustered.clusterId);
  assert.deepEqual([...leafIds].sort(), ["evt-a", "evt-b", "evt-c"]);
  assert.equal(clustered.count, leafIds.length);

  const leaves = leafIds.map((id) => markers.find((marker) => marker.eventId === id));
  assert.equal(
    clustered.current,
    leaves.filter((leaf) => leaf.freshness === "current").length,
  );
  assert.equal(
    clustered.stale,
    leaves.filter((leaf) => leaf.freshness === "stale").length,
  );
  assert.equal(
    clustered.unknown,
    leaves.filter((leaf) => leaf.freshness === "unknown").length,
  );
  assert.equal(clustered.current + clustered.stale + clustered.unknown, clustered.count);
});

test("clicking a cluster zooms to a level where it separates", () => {
  const points = clusters.clusterMapPoints(index, markers, 0);
  const clustered = points.find(
    (point) =>
      point.kind === "cluster" &&
      clusters.clusterLeafIds(index, point.clusterId).includes("evt-a"),
  );
  assert.ok(clustered);
  assert.ok(clustered.expansionZoom > 0);
  assert.ok(clustered.expansionZoom <= clusters.CLUSTER_MAX_ZOOM + 1);

  const expanded = clusters.clusterMapPoints(
    index,
    markers,
    clustered.expansionZoom,
  );
  assert.equal(
    expanded.some(
      (point) => point.kind === "cluster" && point.clusterId === clustered.clusterId,
    ),
    false,
    "the clicked cluster id must no longer be drawn after expansion",
  );
  assert.equal(clusters.countMapPointEvents(expanded), markers.length);
});

test("zooming past the cluster limit reveals individual events", () => {
  const points = clusters.clusterMapPoints(index, markers, 15);
  assert.equal(points.every((point) => point.kind === "event"), true);
  assert.deepEqual(
    points.map((point) => point.marker.eventId).sort(),
    ["evt-a", "evt-b", "evt-c", "evt-d"],
  );
});

test("duplicate marker ids are indexed once, not counted twice", () => {
  const duplicated = [...markers, markers[0], markers[0]];
  const dedupedIndex = clusters.createClusterIndex(duplicated);
  const points = clusters.clusterMapPoints(dedupedIndex, duplicated, 15);
  assert.equal(clusters.countMapPointEvents(points), markers.length);
});

test("unusable coordinates never enter the index", () => {
  const invalid = [
    ...markers,
    { ...markers[0], eventId: "evt-lat", latitude: 120 },
    { ...markers[0], eventId: "evt-lon", longitude: Number.NaN },
  ];
  assert.equal(clusters.dedupeMarkers(invalid).length, markers.length + 0);
  const filteredIndex = clusters.createClusterIndex(invalid);
  const points = clusters.clusterMapPoints(filteredIndex, invalid, 15);
  assert.equal(clusters.countMapPointEvents(points), markers.length);
});

test("selected and nearby markers are drawn once, outside clustering", () => {
  const partition = clusters.partitionMarkers(markers, "evt-a", ["evt-b"]);
  assert.equal(partition.selected?.eventId, "evt-a");
  assert.deepEqual(
    partition.nearby.map((marker) => marker.eventId),
    ["evt-b"],
  );
  assert.deepEqual(
    partition.clusterable.map((marker) => marker.eventId),
    ["evt-c", "evt-d"],
  );

  const nearbyIndex = clusters.createClusterIndex(partition.clusterable);
  const points = clusters.clusterMapPoints(nearbyIndex, partition.clusterable, 15);
  assert.deepEqual(
    points.map((point) => point.marker.eventId).sort(),
    ["evt-c", "evt-d"],
  );
  assert.equal(
    points.some((point) =>
      ["evt-a", "evt-b"].includes(
        point.kind === "event" ? point.marker.eventId : "",
      ),
    ),
    false,
    "selected/nearby records must not be duplicated by the cluster index",
  );

  const withoutHighlight = clusters.partitionMarkers(markers, null, []);
  assert.equal(withoutHighlight.selected, null);
  assert.equal(withoutHighlight.nearby.length, 0);
  assert.equal(withoutHighlight.clusterable.length, markers.length);
});

test("a bbox request only returns points inside that rectangle", () => {
  const points = clusters.clusterMapPoints(index, markers, 15, [-1, -1, 1, 1]);
  assert.deepEqual(
    points.map((point) => point.marker.eventId).sort(),
    ["evt-a", "evt-b", "evt-c"],
  );
});
