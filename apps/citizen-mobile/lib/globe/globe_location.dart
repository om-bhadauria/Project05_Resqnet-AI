/// A validated WGS84 point chosen on the globe and offered to the report form.
class GlobeLocation {
  const GlobeLocation({required this.latitude, required this.longitude});

  final double latitude;
  final double longitude;

  String get coordinateLabel =>
      "${latitude.toStringAsFixed(5)}, ${longitude.toStringAsFixed(5)}";
}
