import "dart:convert";
import "dart:io" show Platform;
import "package:flutter_secure_storage/flutter_secure_storage.dart";
import "package:resqnet_citizen/models/received_alert_notification.dart";

abstract class NotificationHistoryStore {
  Future<List<ReceivedAlertNotification>> getHistory();
  Future<void> save(ReceivedAlertNotification notification);
  Future<void> markAsRead(String id);
  Future<void> markAllAsRead();
  Future<void> clear();
}

class EncryptedNotificationHistoryStore implements NotificationHistoryStore {
  EncryptedNotificationHistoryStore({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage();

  static const _storageKey = "resqnet_alert_notifications_history";
  final FlutterSecureStorage _storage;
  final List<ReceivedAlertNotification> _inMemoryFallback = [];

  bool get _useNative {
    try {
      return Platform.isAndroid || Platform.isIOS;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<List<ReceivedAlertNotification>> getHistory() async {
    if (!_useNative) {
      final copy = List<ReceivedAlertNotification>.from(_inMemoryFallback);
      copy.sort((a, b) => b.receivedAt.compareTo(a.receivedAt));
      return copy;
    }
    try {
      final raw = await _storage.read(key: _storageKey);
      if (raw == null || raw.isEmpty) return [];
      final list = jsonDecode(raw) as List<dynamic>;
      return list
          .map((item) =>
              ReceivedAlertNotification.fromJson(item as Map<String, dynamic>))
          .toList()
        ..sort((a, b) => b.receivedAt.compareTo(a.receivedAt));
    } catch (_) {
      return [];
    }
  }

  @override
  Future<void> save(ReceivedAlertNotification notification) async {
    if (!_useNative) {
      _inMemoryFallback.removeWhere((n) => n.id == notification.id);
      _inMemoryFallback.insert(0, notification);
      return;
    }
    final current = await getHistory();
    final updated = [
      notification,
      ...current.where((n) => n.id != notification.id),
    ];
    // Keep max 50 recent notifications
    final bounded = updated.take(50).toList();
    final encoded = jsonEncode(bounded.map((n) => n.toJson()).toList());
    await _storage.write(key: _storageKey, value: encoded);
  }

  @override
  Future<void> markAsRead(String id) async {
    if (!_useNative) {
      final index = _inMemoryFallback.indexWhere((n) => n.id == id);
      if (index != -1) {
        _inMemoryFallback[index] =
            _inMemoryFallback[index].copyWith(isRead: true);
      }
      return;
    }
    final current = await getHistory();
    final updated = current.map((n) {
      if (n.id == id) return n.copyWith(isRead: true);
      return n;
    }).toList();
    final encoded = jsonEncode(updated.map((n) => n.toJson()).toList());
    await _storage.write(key: _storageKey, value: encoded);
  }

  @override
  Future<void> markAllAsRead() async {
    if (!_useNative) {
      for (var i = 0; i < _inMemoryFallback.length; i++) {
        _inMemoryFallback[i] = _inMemoryFallback[i].copyWith(isRead: true);
      }
      return;
    }
    final current = await getHistory();
    final updated = current.map((n) => n.copyWith(isRead: true)).toList();
    final encoded = jsonEncode(updated.map((n) => n.toJson()).toList());
    await _storage.write(key: _storageKey, value: encoded);
  }

  @override
  Future<void> clear() async {
    if (!_useNative) {
      _inMemoryFallback.clear();
      return;
    }
    await _storage.delete(key: _storageKey);
  }
}

class InMemoryNotificationHistoryStore implements NotificationHistoryStore {
  final List<ReceivedAlertNotification> _items = [];

  @override
  Future<List<ReceivedAlertNotification>> getHistory() async {
    final copy = List<ReceivedAlertNotification>.from(_items);
    copy.sort((a, b) => b.receivedAt.compareTo(a.receivedAt));
    return copy;
  }

  @override
  Future<void> save(ReceivedAlertNotification notification) async {
    _items.removeWhere((n) => n.id == notification.id);
    _items.insert(0, notification);
  }

  @override
  Future<void> markAsRead(String id) async {
    final index = _items.indexWhere((n) => n.id == id);
    if (index != -1) {
      _items[index] = _items[index].copyWith(isRead: true);
    }
  }

  @override
  Future<void> markAllAsRead() async {
    for (var i = 0; i < _items.length; i++) {
      _items[i] = _items[i].copyWith(isRead: true);
    }
  }

  @override
  Future<void> clear() async {
    _items.clear();
  }
}
