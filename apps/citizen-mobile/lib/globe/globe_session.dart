/// Owns the globe's public-data flow: no tokens, no private records.
///
/// The module never calls the API. It asks the host for public events, the
/// host reads the existing public endpoints and replies with a validated
/// snapshot. Renderer and data failures stay separate so the screen can offer
/// an honest fallback instead of an empty globe that looks safe.
library;

import "dart:async";

import "package:flutter/foundation.dart";
import "package:resqnet_citizen/core/api_client.dart";
import "package:resqnet_citizen/globe/globe_bridge.dart";
import "package:resqnet_citizen/globe/globe_contract.dart";
import "package:resqnet_citizen/globe/globe_location.dart";
import "package:resqnet_citizen/globe/globe_snapshot.dart";
import "package:resqnet_citizen/models/disaster_event.dart";
import "package:resqnet_citizen/models/public_incident.dart";
import "package:resqnet_citizen/services/event_repository.dart";
import "package:resqnet_citizen/services/incident_repository.dart";

class GlobeSession extends ChangeNotifier {
  GlobeSession({
    required EventRepository eventRepository,
    required IncidentReadRepository incidentRepository,
    required GlobeBridge bridge,
    required void Function(String eventId) onOpenEvent,
    required void Function(String incidentId) onOpenIncident,
    required void Function(GlobeLocation location) onSelectLocation,
    this.eventLimit = 100,
  }) : _eventRepository = eventRepository,
       _incidentRepository = incidentRepository,
       _bridge = bridge,
       _onOpenEvent = onOpenEvent,
       _onOpenIncident = onOpenIncident,
       _onSelectLocation = onSelectLocation;

  final EventRepository _eventRepository;
  final IncidentReadRepository _incidentRepository;
  final GlobeBridge _bridge;
  final void Function(String eventId) _onOpenEvent;
  final void Function(String incidentId) _onOpenIncident;
  final void Function(GlobeLocation location) _onSelectLocation;

  final int eventLimit;

  int _revision = 0;
  bool _ready = false;
  bool _fetching = false;
  bool _refetchPending = false;
  bool _disposed = false;
  String? _failure;
  String? _dataNotice;
  String? _lastRejectedCode;
  int _snapshotEvents = 0;
  int _snapshotIncidents = 0;

  bool get isReady => _ready;
  bool get isLoadingData => _fetching;
  String? get failureMessage => _failure;
  String? get dataNotice => _dataNotice;
  String? get lastRejectedCode => _lastRejectedCode;
  int get revision => _revision;
  int get snapshotEventCount => _snapshotEvents;
  int get snapshotIncidentCount => _snapshotIncidents;

  void handleMessage(GlobeModuleMessage message) {
    if (_disposed) {
      return;
    }
    switch (message) {
      case GlobeReadyMessage():
        _ready = true;
        _failure = null;
        notifyListeners();
      case GlobeRequestPublicEventsMessage():
        unawaited(requestSnapshot());
      case GlobeSelectEventMessage():
        _onOpenEvent(message.eventId);
      case GlobeSelectIncidentMessage():
        _onOpenIncident(message.incidentId);
      case GlobeSelectLocationMessage():
        _onSelectLocation(
          GlobeLocation(
            latitude: message.latitude,
            longitude: message.longitude,
          ),
        );
      case GlobeErrorMessage():
        _failure = message.message;
        notifyListeners();
    }
  }

  void handleRejected(GlobeContractException error) {
    if (_disposed) {
      return;
    }
    _lastRejectedCode = error.code;
    if (error.code == "credential_field") {
      _dataNotice =
          "A message containing a credential-like field was rejected by the app.";
    }
    notifyListeners();
  }

  void fail(String message) {
    if (_disposed || _failure != null) {
      return;
    }
    _failure = message;
    notifyListeners();
  }

  /// Fetches the public snapshot the module may display. Coalesces duplicate
  /// requests so a refresh burst cannot multiply API traffic.
  Future<void> requestSnapshot() async {
    if (_disposed) {
      return;
    }
    if (_fetching) {
      _refetchPending = true;
      return;
    }
    _fetching = true;
    notifyListeners();

    List<DisasterEvent>? events;
    List<PublicIncident>? incidents;
    try {
      events = (await _eventRepository.fetchEvents(limit: eventLimit)).items;
    } on ApiException {
      events = null;
    } on Exception {
      events = null;
    }
    try {
      incidents = await _incidentRepository.fetchPublicIncidents();
    } on ApiException {
      incidents = null;
    } on Exception {
      incidents = null;
    }

    if (_disposed) {
      return;
    }
    _fetching = false;

    if (events == null && incidents == null) {
      _dataNotice =
          "Public event and report data could not be loaded. The globe is not showing public markers.";
      notifyListeners();
    } else {
      _sendSnapshot(events ?? const [], incidents ?? const []);
      final bothEmpty =
          events != null &&
          incidents != null &&
          events.isEmpty &&
          incidents.isEmpty;
      _dataNotice = switch ((events == null, incidents == null)) {
        (true, false) => "Official events could not be loaded. Public reports only.",
        (false, true) => "Public reports could not be loaded. Official events only.",
        _ => bothEmpty
            ? "No official events or public reports are available to display right now."
            : null,
      };
      notifyListeners();
    }

    if (_refetchPending && !_disposed) {
      _refetchPending = false;
      await requestSnapshot();
    }
  }

  void _sendSnapshot(
    List<DisasterEvent> events,
    List<PublicIncident> incidents,
  ) {
    try {
      final snapshot = buildPublicEventsSnapshot(
        events: events,
        incidents: incidents,
        revision: _revision + 1,
      );
      if (_bridge.sendMessage(snapshot)) {
        _revision += 1;
        _snapshotEvents = snapshot.events.length;
        _snapshotIncidents = snapshot.incidents.length;
      }
    } on GlobeContractException catch (error) {
      handleRejected(error);
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _bridge.dispose();
    super.dispose();
  }
}
