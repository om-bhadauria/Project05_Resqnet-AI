import "package:flutter_test/flutter_test.dart";
import "package:resqnet_citizen/models/report.dart";
import "package:resqnet_citizen/models/session.dart";
import "package:resqnet_citizen/services/session_manager.dart";
import "package:resqnet_citizen/services/session_store.dart";

import "support/fakes.dart";

class _FailingReadStore implements SessionStore {
  @override
  Future<CitizenSession?> read() async {
    throw StateError("Keystore unavailable");
  }

  @override
  Future<void> write(CitizenSession session) async {}

  @override
  Future<void> clear() async {}
}

void main() {
  group("SessionManager authentication and persistence", () {
    test("restores a valid persisted session without signing in", () async {
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore(initial: sampleSession());
      final manager = SessionManager(
        gateway: gateway,
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.restore();

      expect(manager.status, SessionStatus.signedIn);
      expect(manager.isAuthenticated, isTrue);
      expect(manager.email, "citizen@example.test");
      expect(manager.accessToken, "stored-token");
      expect(manager.notice, isNull);
      expect(store.readCalls, 1);
      expect(gateway.loginCalls, 0);
    });

    test("restore is idempotent", () async {
      final store = InMemorySessionStore(initial: sampleSession());
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.restore();
      await manager.restore();

      expect(store.readCalls, 1);
    });

    test("missing session opens signed-out state", () async {
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: InMemorySessionStore(),
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.restore();

      expect(manager.status, SessionStatus.signedOut);
      expect(manager.notice, isNull);
    });

    test("expired session is cleared safely", () async {
      final store = InMemorySessionStore(
        initial: sampleSession(
          expiresAt: testNow.subtract(const Duration(minutes: 1)),
        ),
      );
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.restore();

      expect(manager.status, SessionStatus.signedOut);
      expect(manager.notice, contains("expired"));
      expect(store.current, isNull);
      expect(store.clearCalls, 1);
    });

    test("storage read failure fails closed without exposing details", () async {
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: _FailingReadStore(),
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.restore();

      expect(manager.status, SessionStatus.signedOut);
      expect(manager.accessToken, isNull);
      expect(manager.notice, contains("could not be restored"));
    });

    test("successful sign-in persists the session", () async {
      final gateway = FakeReportGateway();
      final store = InMemorySessionStore();
      final manager = SessionManager(
        gateway: gateway,
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.signIn(
        email: "citizen@example.test",
        password: "correct-horse-battery",
      );

      expect(gateway.loginCalls, 1);
      expect(manager.status, SessionStatus.signedIn);
      expect(manager.accessToken, "token-1");
      expect(manager.expiresAt, testNow.add(const Duration(seconds: 3600)));
      expect(store.writeCalls, 1);
      expect(store.current?.accessToken, "token-1");
      expect(manager.storageWarning, isFalse);
      expect(manager.session.toString(), isNot(contains("token-1")));
    });

    test("rejects an account that is not a citizen", () async {
      final store = InMemorySessionStore();
      final manager = SessionManager(
        gateway: FakeReportGateway(role: "verifier"),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await expectLater(
        manager.signIn(email: "v@example.test", password: "password-1234"),
        throwsA(isA<ReportGatewayException>()),
      );

      expect(manager.status, SessionStatus.restoring);
      expect(manager.accessToken, isNull);
      expect(store.writeCalls, 0);
    });

    test("propagates invalid-credential errors without storing a session", () async {
      final store = InMemorySessionStore();
      final manager = SessionManager(
        gateway: FakeReportGateway(
          loginError: const ReportGatewayException(
            "Email or password was not accepted.",
            statusCode: 401,
          ),
        ),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      try {
        await manager.signIn(email: "a@b.test", password: "password-1234");
        fail("expected ReportGatewayException");
      } on ReportGatewayException catch (error) {
        expect(error.message, "Email or password was not accepted.");
      }
      expect(manager.accessToken, isNull);
      expect(store.writeCalls, 0);
    });

    test("keeps an in-memory session but reports storage failure", () async {
      final store = FailingWriteSessionStore();
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.signIn(
        email: "citizen@example.test",
        password: "correct-horse-battery",
      );

      expect(manager.status, SessionStatus.signedIn);
      expect(manager.isAuthenticated, isTrue);
      expect(manager.storageWarning, isTrue);
      expect(store.current, isNull);
    });

    test("local sign-out clears memory, storage and the last reference", () async {
      final store = InMemorySessionStore();
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.signIn(
        email: "citizen@example.test",
        password: "correct-horse-battery",
      );
      manager.recordSubmission("incident-777");

      await manager.signOut();

      expect(manager.status, SessionStatus.signedOut);
      expect(manager.accessToken, isNull);
      expect(manager.lastSubmissionReference, isNull);
      expect(manager.notice, contains("server session was not revoked"));
      expect(store.current, isNull);
      expect(store.clearCalls, 1);
    });

    test("a rejected token clears the session", () async {
      final store = InMemorySessionStore();
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.signIn(
        email: "citizen@example.test",
        password: "correct-horse-battery",
      );
      manager.recordSubmission("incident-888");

      await manager.handleUnauthorized();

      expect(manager.status, SessionStatus.signedOut);
      expect(manager.accessToken, isNull);
      expect(manager.lastSubmissionReference, isNull);
      expect(manager.notice, contains("expired or was rejected"));
      expect(store.current, isNull);
    });

    test("a stored non-citizen or malformed record is never restored", () async {
      final stored = CitizenSession(
        accessToken: "token",
        email: "citizen@example.test",
        role: "verifier",
        expiresAt: testNow.add(const Duration(hours: 1)),
      );
      final store = InMemorySessionStore(initial: stored);
      final manager = SessionManager(
        gateway: FakeReportGateway(),
        store: store,
        clock: () => testNow,
      );
      addTearDown(manager.dispose);

      await manager.restore();

      expect(manager.status, SessionStatus.signedOut);
      expect(manager.accessToken, isNull);
    });
  });
}
