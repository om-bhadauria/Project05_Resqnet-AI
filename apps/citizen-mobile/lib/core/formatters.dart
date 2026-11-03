const _months = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

/// Formats a server UTC timestamp in the device's local time.
///
/// No external date package is used; the app only needs one compact format.
String formatTimestamp(DateTime? value) {
  if (value == null) {
    return "Time not provided";
  }
  final local = value.toLocal();
  final hour = local.hour.toString().padLeft(2, "0");
  final minute = local.minute.toString().padLeft(2, "0");
  return "${local.day.toString().padLeft(2, "0")} "
      "${_months[local.month - 1]} ${local.year} · $hour:$minute local";
}

String formatDate(DateTime? value) {
  if (value == null) {
    return "Date not provided";
  }
  final local = value.toLocal();
  return "${local.day.toString().padLeft(2, "0")} "
      "${_months[local.month - 1]} ${local.year}";
}

String titleCaseToken(String value) {
  final normalized = value.replaceAll("_", " ").trim();
  if (normalized.isEmpty) {
    return value;
  }
  return normalized
      .split(" ")
      .where((part) => part.isNotEmpty)
      .map((part) => "${part[0].toUpperCase()}${part.substring(1)}")
      .join(" ");
}
