# Phase 2C.2 — Flutter `PublicIncident` Contract Alignment

Date: 2026-11-06
Repository: `E:\project\RESQNET-AI`
Scope: Flutter public incident model, its direct constructor call site, and model tests only.

---

## 1. Summary

The canonical public incident contract requires `data_classification` with an enum of `demo` / `operational`. The Flutter `PublicIncident` model previously collapsed this field into a boolean (`isDemo`) and treated the record as **operational (non-demo)** whenever the field was missing, invalid, or simply not `"demo"`. That silently presented unclassifiable records as operational.

Phase 2C.2 replaces that logic with an explicit, type-safe `PublicIncidentClassification` enum:

- `data_classification` is parsed explicitly.
- Only `"demo"` and `"operational"` are accepted.
- Missing, `null`, non-string, or unrecognized tokens fail closed to `demo`.
- `is_demo == true` still overrides a contradictory `data_classification`.
- `isDemo` remains available as a derived getter over the normalized classification.

No shared contract, backend source, dependency, database, Gradle, deployment, or environment file was changed.

---

## 2. Step 1 — Canonical contract evidence

Source read: `shared/contracts/public_incident.v1.json` (unmodified).

| Evidence | Location | Content |
|---|---|---|
| Field is required | `public_incident.v1.json:8-20` | `"data_classification"` is listed in the root `required` array (line 19) |
| Allowed values | `public_incident.v1.json:98-102` | `"data_classification": { "type": "string", "enum": ["demo", "operational"], ... }` |
| Strict object | `public_incident.v1.json:7` | `"additionalProperties": false` |
| Legacy boolean present | `public_incident.v1.json:94-97` | `"is_demo": { "type": "boolean" }` |
| Meaning | `public_incident.v1.json:101` | "Explicit provenance marker so simulated records are never presented as operational observations." |

Server-side provenance was confirmed and left untouched:

- `backend/app/incidents/public_view.py:105` — `data_classification="demo" if incident.is_demo else "operational"`. The value is derived on the server from the stored `is_demo` flag.
- `backend/app/incidents/schemas.py:195-218` — `PublicIncidentResponse.data_classification: Literal["demo", "operational"]`.
- `backend/app/incidents/schemas.py:114-125` — operator/own-history `IncidentResponse` exposes only `is_demo`, confirming classification is part of the public projection, not an operator field.

This field is a **provenance label**, not a client authorization control. The Flutter app uses it only for display/derivation; it does not gate access or trust decisions on it.

**Verdict:** the contract mandates the field; the Flutter model was out of alignment. The contract and backend were not modified.

---

## 3. Step 2 — Model changes

File: `apps/citizen-mobile/lib/models/public_incident.dart`

### 3.1 New type

```dart
enum PublicIncidentClassification {
  demo("demo"),
  operational("operational");

  const PublicIncidentClassification(this.apiValue);

  final String apiValue;

  /// Unknown or missing tokens fall back to [demo] so an unclassifiable record
  /// is never presented as operational.
  static PublicIncidentClassification fromApiValue(Object? value) {
    for (final classification in PublicIncidentClassification.values) {
      if (classification.apiValue == value) {
        return classification;
      }
    }
    return PublicIncidentClassification.demo;
  }
}
```

This follows the existing `IncidentType` pattern in `apps/citizen-mobile/lib/models/report.dart:1-18` (enum with `apiValue` and a static parser), but — unlike `IncidentType.fromApiValue`, which returns `null` — the parser returns a non-null, fail-closed value.

### 3.2 Model field and derivation

- Constructor parameter changed from `required this.isDemo` to `required this.dataClassification`.
- Field changed from `final bool isDemo` to `final PublicIncidentClassification dataClassification`.
- Added `bool get isDemo => dataClassification == PublicIncidentClassification.demo;`.

All existing UI reads (`incident.isDemo` in home, nearby, status, globe snapshot, etc.) keep working unchanged because the getter is preserved and now derives from normalized classification.

### 3.3 Parsing

```dart
final dataClassification = json["is_demo"] == true
    ? PublicIncidentClassification.demo
    : PublicIncidentClassification.fromApiValue(
        json["data_classification"],
      );
```

Resulting behavior matrix:

| `is_demo` | `data_classification` | Normalized classification | `isDemo` |
|---|---|---|---|
| `true` | `"operational"` | `demo` (override) | `true` |
| `true` | missing / invalid | `demo` | `true` |
| `false` or absent | `"operational"` | `operational` | `false` |
| `false` or absent | `"demo"` | `demo` | `true` |
| `false` or absent | missing | `demo` | `true` |
| `false` or absent | `"live"`, `""`, `" demo"`, `1`, `null` | `demo` | `true` |

The previous implementation returned `isDemo: false` for every row where `data_classification` was missing or invalid — the exact fail-open behavior this phase removes.

### 3.4 Fail-closed guarantee

`PublicIncidentClassification.fromApiValue` performs exact matching against enum tokens. Any value that is not exactly `"operational"` or `"demo"` becomes `demo`. There is no code path that promotes an unknown or unclassifiable record to `operational`.

---

## 4. Direct constructor call sites

All direct `PublicIncident(...)` construction was inventoried with repository-wide grep (excluding generated `build/` and the vendored globe asset):

| Call site | Action |
|---|---|
| `apps/citizen-mobile/lib/models/public_incident.dart:114` (inside `fromJson`) | Updated to pass `dataClassification` |
| `apps/citizen-mobile/test/globe_contract_test.dart:371` | Updated to derive the enum from its existing `isDemo` helper flag |

Updated test helper:

```dart
dataClassification: isDemo
    ? PublicIncidentClassification.demo
    : PublicIncidentClassification.operational,
```

No other direct constructor calls exist. `globe_bridge_test.dart:21-30` uses `GlobeIncidentPayload`, a separate type, and was not modified. `sampleIncident()` / `sampleIncidentJson()` in `test/support/fakes.dart` go through `fromJson` and required no change.

---

## 5. Step 3 — Regression tests

Added to the existing `PublicIncident` group in `apps/citizen-mobile/test/models_test.dart`. No existing test was removed, skipped, or weakened.

| # | Test name | Requirement covered | Assertions |
|---|---|---|---|
| 1 | `recognizes demo classification` (extended) | Explicit demo | `dataClassification == demo`, `isDemo == true` |
| 2 | `parses an explicit operational classification` | Explicit operational | `dataClassification == operational`, `isDemo == false` |
| 3 | `defaults a missing classification to demo` | Missing classification | `dataClassification == demo`, `isDemo == true` |
| 4 | `defaults an invalid classification to demo` | Invalid classification (`"live"`, `""`, `" demo"`, `1`, `null`) | `dataClassification == demo`, `isDemo == true` for each |
| 5 | `is_demo true overrides a contradictory operational classification` | Boolean override | `dataClassification == demo`, `isDemo == true` |
| 6 | `parses the privacy-reduced public projection` (extended) | Existing behavior intact | Added `dataClassification == operational`; all prior assertions retained |
| — | `rejects a record without a public location` (unchanged) | Existing behavior intact | Still throws `FormatException` |

---

## 6. Step 4 — Validation

Environment: Flutter 3.47.8 (stable), Dart 3.13.7, working directory `apps/citizen-mobile`.

### 6.1 Static analysis

```bash
flutter analyze
```

```
Analyzing citizen-mobile...
No issues found! (ran in 18.3s)
```

Exit code: `0`.

### 6.2 Test suite

```bash
flutter test --no-pub
```

```
00:46 +172: All tests passed!
```

| Measure | Result |
|---|---|
| Tests executed | **172** |
| Passed | **172** |
| Failed | **0** |
| Skipped | **0** |
| Baseline (Phase 2C.1) | 168 |
| New tests | 4 |
| Duration | 46 s |

The four new public-incident tests executed as `+113` through `+116`; the extended demo and projection tests passed as part of the same run.

Full log: `/tmp/resqnet-phase2c2-flutter-test.log`.

### 6.3 Out-of-scope verification

| Check | Command | Result |
|---|---|---|
| Shared contract unchanged | `git status -- shared` | empty |
| Backend source/tests unchanged by this phase | `git status -- backend/app backend/tests` | only Phase 2B files (`app/satellite/identity.py`, `tests/test_satellite_mpc_stac.py`), no Phase 2C.2 edits |
| Dependencies unchanged | `git diff --numstat -- apps/citizen-mobile/pubspec.yaml apps/citizen-mobile/pubspec.lock` | empty |
| Android Gradle unchanged | `git diff --numstat -- apps/citizen-mobile/android` | empty |
| Active databases unchanged | `sha256sum resqnet-local.db test.db backend/test.db` | see below |

Database hashes match the Phase 2B baseline exactly:

| Database | SHA-256 | Result |
|---|---|---|
| `resqnet-local.db` | `50aa57ee0aa44a5cf170c25b454f254b7c96227ca06630fedb9dc46fc4a8c778` | unchanged |
| `test.db` | `434fcca60daf42fe1a4ee55edb73087b09681242a3892fa3933de828fd6bafae` | unchanged |
| `backend/test.db` | `fbb3507e8ea300313329ae1ee0b5858f14332510f58b07629732555acc17a3fd` | unchanged |

No migration, dependency installation, deployment, or external API call was performed.

---

## 7. Files changed

| File | Change |
|---|---|
| `apps/citizen-mobile/lib/models/public_incident.dart` | Added `PublicIncidentClassification`; replaced `isDemo` field with `dataClassification` plus derived `isDemo` getter; fail-closed parsing with `is_demo` override |
| `apps/citizen-mobile/test/models_test.dart` | Extended two existing tests; added four regression tests |
| `apps/citizen-mobile/test/globe_contract_test.dart` | Updated the single direct constructor call to pass the enum |
| `docs/PHASE_2C_2_CONTRACT_ALIGNMENT_REPORT.md` | This report |

Diff totals for application code and tests: 3 files, 100 insertions, 5 deletions.

No shared contract, backend, dependency, database, Android/Gradle, deployment, or environment file was modified.

---

## 8. Remaining limitations

- The Flutter app still exposes only a derived `isDemo` boolean to UI code; no screen currently displays the classification label itself. This is sufficient for the existing demo-badge behavior but does not add new provenance UI.
- `OwnedIncident` (`apps/citizen-mobile/lib/models/owned_incident.dart:100`) continues to parse only `is_demo`. This is correct for `/api/v1/incidents/mine`, whose response schema omits `data_classification`; it was intentionally left unchanged.
- The parser is intentionally strict: a token with incidental whitespace or different casing (for example `" demo"` or `"Demo"`) is treated as invalid and falls back to `demo`. If the backend ever emits non-canonical tokens, this should surface as a contract violation rather than be silently trimmed.
- Contract-to-client automation (schema validation in CI) is out of scope for this phase and was not added.
- Flutter tests were run on the host test runner only; no APK rebuild or device verification was part of this phase.
