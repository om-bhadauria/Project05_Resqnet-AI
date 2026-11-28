# RESQNET-AI — Phase 2C.1: Flutter Shader Cache Remediation

**Date:** 2026-11-06
**Scope:** Remove the stale generated `unit_test_assets` bundle identified in Phase 2B and regenerate it with the active Flutter 3.47.8 SDK.
**Status:** Complete. All 168 Flutter tests pass; no shader decode failures remain.

**Verdict: PASS.**

---

## 1. Summary

The eight `ink_sparkle.frag` failures recorded in Phase 2A were caused by a generated test asset bundle produced by Flutter 3.35.7. Phase 2B proved this by byte comparison: the cached bundle was identical to the 3.35.7 `impellerc` output and different from the 3.47.8 output.

Phase 2C.1 removed **only** `apps/citizen-mobile/build/unit_test_assets`, regenerated it with `flutter test --no-pub` under Flutter 3.47.8, and re-ran the complete suite. The regenerated shader now matches the 3.47.8 compiler output exactly.

---

## 2. Safety inspection (before deletion)

| Check | Evidence | Result |
|---|---|---|
| Exact Flutter project directory | `E:\project\RESQNET-AI\apps\citizen-mobile`; `pubspec.yaml` name `resqnet_citizen` | Confirmed |
| Target exists | `build/unit_test_assets` present, 3.7 MB, 11 files | Confirmed |
| Shader matches Phase 2B record | 12,936 bytes, SHA-256 `2abd19f4…cdab0` | Confirmed |
| Generated artifacts only | `AssetManifest.bin`, `AssetManifest.json`, `FontManifest.json`, `NOTICES.Z`, `NativeAssetsManifest.json`, `assets/globe/*` copies, `fonts/MaterialIcons-Regular.otf`, `shaders/ink_sparkle.frag` | Confirmed |
| No source, user data, or manual assets | No `.dart`, `.db`, image, `.md`, or `.yaml` files; no symlinks; no references outside `build/`; project source globe assets still exist under `assets/globe/` | Confirmed |
| Ignored generated path | `git check-ignore` → `.gitignore:27:build/` | Confirmed |
| Scope of deletion | Only `build/unit_test_assets`; the other 11 `build/` subdirectories remain | Confirmed |

Pre-deletion directory tree hash:

```
e76f731f59dac984aadc14f1f356eb77474693a6a7006d8e89c664f583e86580
```

No condition failed, so remediation proceeded.

---

## 3. Remediation

Exact directory removed:

```
E:\project\RESQNET-AI\apps\citizen-mobile\build\unit_test_assets
```

It was removed with:

```bash
rm -rf -- build/unit_test_assets
```

The whole `build/` directory was **not** deleted and `flutter clean` was **not** run. The remaining `build/` entries (`app`, `test_cache`, plugin caches, etc.) were left untouched.

---

## 4. Rebuild and test

Command, run from `apps/citizen-mobile`:

```bash
flutter test --no-pub
```

`--no-pub` prevented dependency resolution. During the run Flutter regenerated `build/unit_test_assets` with the active SDK's `impellerc`.

### 4.1 Full result

```
00:48 +168: All tests passed!
```

| Measure | Result |
|---|---|
| Tests executed | **168** (counter advanced +1 through +168) |
| Passed | **168** |
| Failed | **0** |
| Skipped | **0** (no `~` markers in the output) |
| Shader decode failures | **0** (`INVALID_ARGUMENT` / `ink_sparkle` / `Runtime stages` absent) |
| Duration | 48 s |

The eight previously failing tests now pass, including `app_shell_test`, `demo_variant_test`, `event_detail_test`, `globe_screen_test`, `my_reports_test`, `reporting_flow_test`, `report_prefill_test`, and `stage3_evidence_flow_test`.

The complete output was captured to `%TEMP%\resqnet-phase2c1-flutter-test.log`.

---

## 5. Before/after shader

| State | Size | SHA-256 | Compiler match |
|---|---|---|---|
| Before (stale) | 12,936 B | `2abd19f43d979384076122e421bfd807b0d1dde0a702f7713ff8fbc73870dab0` | Flutter 3.35.7 output (byte-identical) |
| After (regenerated) | 13,472 B | `ae7b534a900971131e73bf9cee9b038b5bb9450a582a516c9dc5ab3c43c75f3a` | Flutter 3.47.8 output (byte-identical) |

The after hash matches the 3.47.8 `impellerc` result measured independently in Phase 2B, confirming the active engine is now loading a bundle it produced.

Regenerated bundle: 11 files, tree hash `f499aaff70687cda96406aaf47ba1752bf9314976a2e4534bab744496ae4001a`. The file set reflects 3.47.8 output: `AssetManifest.json` is replaced by `AssetManifest.bin`, and `shaders/stretch_effect.frag` is present alongside `ink_sparkle.frag`.

---

## 6. Verification of untouched files

Hashes were captured before deletion and after the test run.

| File / area | Before | After | Result |
|---|---|---|---|
| `pubspec.lock` | `d7df3f8e…a16180800` | `d7df3f8e…a16180800` | unchanged |
| `pubspec.yaml` | `e213df0f…79ccdbb` | `e213df0f…79ccdbb` | unchanged |
| `android/settings.gradle.kts` | `12ec5e66…f58cf` | `12ec5e66…f58cf` | unchanged |
| `android/app/build.gradle.kts` | `816aaf7c…974bc` | `816aaf7c…974bc` | unchanged |
| `gradle-wrapper.properties` | `a23faf39…622ac` | `a23faf39…622ac` | unchanged |
| `apps/citizen-mobile/lib` tree hash | `676375cf…05ead9` | `676375cf…05ead9` | unchanged |
| `resqnet-local.db` | `50aa57ee…4a8c778` | `50aa57ee…4a8c778` | unchanged |
| `test.db` | `434fcca6…bafae` | `434fcca6…bafae` | unchanged |
| `backend/test.db` | `fbb3507e…17a3fd` | `fbb3507e…17a3fd` | unchanged |

`git status` shows no new tracked change from this task. `build/` is gitignored, so the regenerated bundle does not appear. The pre-existing Phase 2B backend modifications and untracked documents are unchanged.

No Flutter, Dart, Gradle, AGP, Kotlin, or dependency version was changed. No database was opened for writing.

---

## 7. Files changed

| Path | Change |
|---|---|
| `apps/citizen-mobile/build/unit_test_assets` | Deleted and regenerated (generated artifact, gitignored) |
| `docs/PHASE_2C_1_FLUTTER_SHADER_REPORT.md` | This report |

No application source, test, dependency, Gradle, contract, or configuration file was modified.

---

## 8. Remaining issues

- **Android debug build:** still blocked by the three Flutter 3.47.8 toolchain floors described in Phase 2B §5 (Gradle 8.14.0, AGP 8.11.1, Kotlin 2.2.20). Out of scope for this task.
- **Contract drift:** Flutter `PublicIncident` still omits `data_classification`; correction remains pending in the Phase 2 CI work. Out of scope.
- **Cache recurrence:** running the test suite with a different Flutter SDK can repopulate `unit_test_assets` with that SDK's bundle again. Regenerating the directory with the active SDK resolves it; no source change is required.

Stopped after this task. No contract correction and no Android toolchain upgrade was started.
