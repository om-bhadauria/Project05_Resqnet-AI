# Phase 2C.3 — Android Toolchain Upgrade Report

Date: 2026-11-06
Repository: `E:\project\RESQNET-AI`
Scope: upgrade the Android build toolchain for `apps/citizen-mobile` to versions compatible with the installed Flutter 3.47.8 SDK and produce a debug APK.

No release build/signing, deployment, database change, backend change, shared-contract change, Flutter dependency upgrade, or unrelated refactoring was performed.

## 1. Environment (unchanged)

| Item | Value |
| --- | --- |
| Flutter | 3.47.8 (stable), framework revision `737ba8f885`, engine `dfd2e6cb7d319db05e3bf1503f3e2ac60f6288a2` (`cf636b1dfb`) |
| Dart | 3.13.7 |
| Flutter-configured JDK | 21.0.12.1 (Temurin) — `flutter config`: `jdk-dir: C:\Users\ombha\develop\jdk-21` |
| System `JAVA_HOME` | JDK 26.0.1 (not used by Flutter; relevant only for direct `gradlew` runs) |
| Android SDK | `C:\Users\ombha\AppData\Local\Android\Sdk`, build-tools 35.0.0 and 36.0.0 |
| compileSdk / targetSdk / minSdk | 36 / 36 / 24 (unchanged) |
| Pub cache | `C:\Users\ombha\AppData\Local\Pub\Cache` (different drive than the project on `E:`) |

## 2. Before / after

| Component | Before | After | Changed |
| --- | --- | --- | --- |
| Gradle wrapper | 8.12 (`-all`) | 8.14.3 (`-all`) | Yes |
| Android Gradle Plugin | 8.9.1 | 8.13.2 | Yes |
| Kotlin Gradle Plugin | 2.1.0 | 2.3.20 | Yes |
| Java source/target compatibility | 11 | 17 | Yes |
| Kotlin `jvmTarget` | 11 (`kotlinOptions`) | 17 (`kotlin.compilerOptions`) | Yes |
| JDK used by build | 21 | 21 | No |
| Flutter / Dart SDK | 3.47.8 / 3.13.7 | 3.47.8 / 3.13.7 | No |
| compileSdk / targetSdk / minSdk | 36 / 36 / 24 | 36 / 36 / 24 | No |
| Application IDs / flavors / permissions | `com.resqnet.citizen`, `com.resqnet.citizen.demo` | unchanged | No |
| Signing configuration | debug signing for release block | unchanged | No |
| Flutter dependencies | — | — | No |

## 3. Compatibility evidence

All thresholds were read from the installed Flutter 3.47.8 SDK, not assumed.

- `flutter_tools/gradle/src/main/kotlin/DependencyVersionChecker.kt`
  - `warnGradleVersion = 9.1.0`, `errorGradleVersion = 8.14.0` (lines 94–96)
  - `warnAGPVersion = 9.0.1`, `errorAGPVersion = 8.11.1` (lines 103–105)
  - `warnKGPVersion = 2.3.20`, `errorKGPVersion = 2.2.20` (lines 107–109)
  - Java floor 17 (line 128 path `checkJavaVersion`)
- `flutter_tools/lib/src/android/gradle_utils.dart`
  - Template targets: Gradle `9.3.1` (line 36), AGP `9.1.0` (line 44), KGP `2.4.0` (line 52), compileSdk `36` (line 61)
  - KGP 2.3.x supports Gradle `7.6.3` to `<9.5.99` (lines 598–604)
  - KGP 2.3.10–2.3.29 supports AGP `8.2.2` to `<9.2.99` (lines 716–722)
  - KGP 2.2.20 documented AGP max is `8.11.1` (lines 730–734)
  - `GradleForAgp`: AGP 8.11–8.13 requires Gradle `8.14`; AGP 9.0 requires `9.1.0`; AGP 9.1 requires `9.3.1` (lines 1134–1141)
  - Java/Gradle table: Java 21 requires Gradle `>= 8.4` (lines 1341–1349)

**Why Kotlin 2.3.20 instead of the proposed 2.2.20:** every current Android plugin declares AGP 8.13.1/8.13.2, while Flutter's own compatibility matrix documents KGP 2.2.20 only up to AGP 8.11.1. KGP 2.3.20 covers AGP up to 9.2.x and Gradle up to 9.5.x, satisfies the Gradle 8.14.3 requirement, and matches Flutter's warning threshold. AGP 9.x was not chosen because this task targets the 8.13.x line and AGP 9 would require Gradle 9.1+/9.3.1 and a broader plugin revalidation.

**Plugin compatibility check (pub cache `android/build.gradle[.kts]` files):**

| Plugin | Version | Declared AGP | Declared Kotlin | minSdk | Notes |
| --- | --- | --- | --- | --- | --- |
| webview_flutter_android | 4.12.0 | 8.13.1 | 2.3.0 | 24 | JVM 17 |
| image_picker_android | 0.8.13+17 | 8.13.1 | 2.3.20 | 24 | |
| flutter_secure_storage | 10.3.4 | 8.13.2 | — | 23 | compileSdk 36 |
| flutter_plugin_android_lifecycle | 2.0.34 | 8.13.1 | — | 24 | |
| package_info_plus | 9.0.1 | 8.12.1 | 2.2.0 | 19 | |
| geolocator_android | 5.2.1 | 9.0.1 in module `buildscript` (ignored by Gradle parent-first classloading) | — | flutter | Java 8 source/target |
| jni / jni_flutter | 1.1.1 / 1.0.4+1 | — | — | 21 | compileSdk 35, NDK via `flutter.ndkVersion` |

Resulting mutual compatibility: Gradle 8.14.3 ↔ AGP 8.13.2 (minimum 8.14) ↔ KGP 2.3.20 (Gradle 7.6.3–9.5.99, AGP 8.2.2–9.2.99) ↔ JDK 21 (Gradle ≥ 8.4).

## 4. Work protection

- `git status` before the upgrade: `C:\Users\ombha\resqnet-backups\phase2c3-android-20261106\git-status-before.txt`
- `git rev-parse HEAD` before: `ccba397c4cdd17a347b378cacd7ed8d6f5ccbfc1` (`git-head-before.txt`)
- No unexpected changes existed in the Android Gradle files before editing.
- Backup location (outside the source tree): `C:\Users\ombha\resqnet-backups\phase2c3-android-20261106\`
  - `android/settings.gradle.kts`, `android/build.gradle.kts`, `android/app/build.gradle.kts`, `android/gradle/wrapper/gradle-wrapper.properties`, `android/gradle.properties`, `android/local.properties`
  - All copies verified byte-identical with `cmp` at backup time.
- Pre-upgrade SHA-256:

| File | SHA-256 |
| --- | --- |
| `android/settings.gradle.kts` | `12ec5e66e6a1cc90fcd73cfae78c87e6ca9637dc3a860c90253af63aa1af58cf` |
| `android/build.gradle.kts` | `218f400e3fff31c9c986a2535dfb974560e1b4d33cc27b7c1fee96a2b7e44454` |
| `android/app/build.gradle.kts` | `816aaf7cf96d319119860cc12e79254ba1e5095829cb91ebd633cef2f93974bc` |
| `android/gradle/wrapper/gradle-wrapper.properties` | `a23faf39f936281e98c22c568a812ded3684a61fcf683bbd1aac2e85691622ac` |
| `android/gradle.properties` | `ed1fe0052549a8cdf4bf95c31ac83fcef973c42a297e8432d697122e3dbd62c7` |
| `android/local.properties` | `7536ac71018ef377e644384dc2c55ddaa5f5b3e9445c310e16593d09456606be` |

## 5. Files modified

1. `apps/citizen-mobile/android/gradle/wrapper/gradle-wrapper.properties`
   - `distributionUrl` changed from `gradle-8.12-all.zip` to `gradle-8.14.3-all.zip`.

2. `apps/citizen-mobile/android/settings.gradle.kts`
   - `com.android.application` `8.9.1` → `8.13.2`
   - `org.jetbrains.kotlin.android` `2.1.0` → `2.3.20`

3. `apps/citizen-mobile/android/app/build.gradle.kts`
   - `compileOptions` source/target `11` → `17` (lines 13–16).
   - Removed the deprecated `kotlinOptions { jvmTarget = ... }` block (KGP 2.3.20 no longer exposes that DSL).
   - Added a top-level `kotlin { compilerOptions { jvmTarget = JvmTarget.JVM_17 } }` block (lines 55–59).
   - Untouched: namespace/applicationId, flavors `live`/`demo`, debug signing for the release block, `compileSdk`/`minSdk`/`targetSdk`, version from pubspec.

4. `apps/citizen-mobile/android/gradle.properties`
   - Flutter's Gradle migrator automatically appended `android.builtInKotlin=false` and `android.newDsl=false` during the first build.
   - Added `kotlin.incremental=false` (Section 6).

Unchanged and verified: `android/build.gradle.kts` and `android/local.properties` (hashes identical to backup), `AndroidManifest.xml` files, `pubspec.yaml`, `pubspec.lock`, all Dart sources (the three Dart files already modified before this task belong to Phase 2C.2).

Post-upgrade SHA-256:

| File | SHA-256 |
| --- | --- |
| `android/settings.gradle.kts` | `e2f846291e3d79ea5b6c986dba05ec48d785283a64cae6d901008959745df7a2` |
| `android/app/build.gradle.kts` | `405d6a3c122c2bf70e8faa46786233f0df0dd63d3e2b2834f789a22bd300f314` |
| `android/gradle/wrapper/gradle-wrapper.properties` | `b76c1d64432fdb493f8fefbbfb36adb213609481921c2874ada808e0be2c0700` |
| `android/gradle.properties` | `782345549139bc9649a3eeb98308f836ad2d17a13f191f314a868c71af523df8` |
| `android/build.gradle.kts` (unchanged) | `218f400e3fff31c9c986a2535dfb974560e1b4d33cc27b7c1fee96a2b7e44454` |
| `android/local.properties` (unchanged) | `7536ac71018ef377e644384dc2c55ddaa5f5b3e9445c310e16593d09456606be` |

### Rollback

Copy the backed-up files back over the working tree:

```bash
cp -a "C:/Users/ombha/resqnet-backups/phase2c3-android-20261106/android/." \
      "E:/project/RESQNET-AI/apps/citizen-mobile/android/"
cmp "C:/Users/ombha/resqnet-backups/phase2c3-android-20261106/android/settings.gradle.kts" \
    "E:/project/RESQNET-AI/apps/citizen-mobile/android/settings.gradle.kts"
# Repeat cmp for build.gradle.kts, app/build.gradle.kts,
# gradle/wrapper/gradle-wrapper.properties, gradle.properties, local.properties.
```

After restoring, remove only generated build output (`apps/citizen-mobile/build/`) and rebuild.

## 6. Failure encountered and resolution

The first `flutter build apk --debug --no-pub` run on the upgraded toolchain failed after 778.6 s with three Gradle failures — `:image_picker_android:compileDebugKotlin`, `:package_info_plus:compileDebugKotlin`, `:webview_flutter_android:compileDebugKotlin`:

```
java.lang.Exception: Could not close incremental caches in
E:\project\RESQNET-AI\apps\citizen-mobile\build\<module>\kotlin\compileDebugKotlin\cacheable\caches-jvm\jvm\kotlin
Caused by: java.lang.IllegalArgumentException: this and base files have different roots:
C:\Users\ombha\AppData\Local\Pub\Cache\hosted\pub.dev\...\*.kt and
E:\project\RESQNET-AI\apps\citizen-mobile\android
```

Diagnosis (toolchain/environment, not a version or plugin incompatibility):

- KGP 2.3.20 uses Build Tools API snapshot-based incremental compilation. `kotlin-build-tools-impl-2.3.20` constructs `FileLocations(rootProjectDir, moduleBuildDir)` from `ROOT_PROJECT_DIR`/`MODULE_BUILD_DIR` and always supplies it to the incremental runner (verified with `javap` on `JvmCompilationOperationImpl`).
- `FileLocations.getRelocatablePathConverterForSourceFiles()` always returns `RelocatableFileToPathConverter`, which calls `relativeTo(rootProjectDir)`. Plugin sources in the pub cache are on `C:` while the Gradle root project is on `E:`, so relativization throws.
- The failure is inherent to this Kotlin incremental-compilation path on a cross-drive layout, not to AGP/KGP version resolution; deleting caches cannot fix it because the converter is applied on write.

Confirmed fix on one failing module without changing versions:

```
./gradlew :package_info_plus:compileDebugKotlin --rerun-tasks -Pkotlin.incremental=false \
  -Dorg.gradle.java.home="C:/Users/ombha/develop/jdk-21" --offline
→ BUILD SUCCESSFUL in 34s (11 tasks executed)
```

Applied fix: `kotlin.incremental=false` in `apps/citizen-mobile/android/gradle.properties`, with an inline comment. No AGP/Kotlin/Gradle version was changed. Kotlin incremental compilation is therefore disabled for this project and rebuilds are slower; it can be re-enabled if the pub cache and the project ever share one drive.

## 7. Validation (exact commands and results)

Run from `E:\project\RESQNET-AI\apps\citizen-mobile` with Flutter 3.47.8 and JDK 21.

| Step | Command | Result |
| --- | --- | --- |
| 1 | `flutter analyze` | Exit 0 — `No issues found! (ran in 12.6s)` |
| 2 | `flutter test --no-pub` | Exit 0 — `00:37 +172: All tests passed!` (172/172, no skipped/suppressed tests) |
| 3 | `flutter build apk --debug --no-pub` | Gradle `assembleDebug` succeeded in 388.6 s and produced both flavor APKs; Flutter then exited 1 with `Gradle build failed to produce an .apk file` because the app defines flavors and no `--flavor` was passed, so the tool looks for a non-flavored `app-debug.apk` |
| 3a | `flutter build apk --debug --no-pub --flavor live` | Exit 0 — `√ Built build\app\outputs\flutter-apk\app-live-debug.apk` (82.5 s) |
| 3b | `flutter build apk --debug --no-pub --flavor demo` | Exit 0 — `√ Built build\app\outputs\flutter-apk\app-demo-debug.apk` (41.3 s) |

The exit-1 behavior of step 3 is the pre-existing flavor template configuration (flavors existed since Phase 4), not a toolchain failure: the Gradle phase compiled and packaged both variants successfully (APK timestamps 18:33/18:34). The authoritative build commands for this repository are the flavor-specific ones in 3a/3b.

## 8. APK verification

Both APKs were built today (2026-11-06) with the upgraded toolchain. Nothing was installed on a device and nothing was distributed.

| Property | Live | Demo |
| --- | --- | --- |
| Path | `apps/citizen-mobile/build/app/outputs/flutter-apk/app-live-debug.apk` | `apps/citizen-mobile/build/app/outputs/flutter-apk/app-demo-debug.apk` |
| Gradle output path | `build/app/outputs/apk/live/debug/app-live-debug.apk` | `build/app/outputs/apk/demo/debug/app-demo-debug.apk` |
| Size | 160,954,332 bytes (153.50 MiB) | 160,953,624 bytes (153.50 MiB) |
| SHA-256 | `14af9f2acab83e4ae03130469cfca543bf7672608e5046fbebf3038cc0f6101b` | `383e6dcb406602d3c377bfcef6569ac8fabed2890e97fd188a239bc0d19dd511` |
| Package ID | `com.resqnet.citizen` | `com.resqnet.citizen.demo` |
| App label | `RESQNET Citizen` | `RESQNET Citizen Demo` |
| versionName / versionCode | `0.1.0` / `1` | `0.1.0` / `1` |
| minSdk / targetSdk / compileSdk | 24 / 36 / 36 | 24 / 36 / 36 |
| Native ABIs | arm64-v8a, armeabi-v7a, x86_64 | arm64-v8a, armeabi-v7a, x86_64 |
| Signature | `CN=Android Debug, O=Android, C=US` (debug key), 1 signer, APK Signature Scheme v2 verified | same |
| v1 / v3 / v4 schemes | false / false / false | false / false / false |

Commands used: `aapt2 dump badging`, `apksigner verify --print-certs/--verbose` from `build-tools/36.0.0`, `sha256sum`.

## 9. Remaining warnings and blockers

1. **Flutter deprecation warnings (non-fatal):** Gradle 8.14.3 will "soon be dropped" (wants ≥ 9.1.0) and AGP 8.13.2 will "soon be dropped" (wants ≥ 9.0.1). The Flutter 3.47.8 template targets Gradle 9.3.1 / AGP 9.1.0 / KGP 2.4.0. Moving to AGP 9/Gradle 9 is a separate, larger upgrade requiring removal of the `android.builtInKotlin`/`android.newDsl` flags and revalidation of every plugin; it is out of scope for Phase 2C.3.
2. **Gradle deprecation warnings:** "Deprecated Gradle features were used … incompatible with Gradle 9.0", originating from plugins and project configuration.
3. **geolocator_android 5.2.1:** declares Java 8 source/target (obsolete Java options warning) and an AGP 9.0.1 buildscript classpath that Gradle ignores in favor of the root project's AGP 8.13.2.
4. **Kotlin incremental compilation disabled** (`kotlin.incremental=false`) because Kotlin 2.x relocatable caches cannot relativize `C:` pub-cache sources against the `E:` project root. Rebuilds are slower until both locations share a drive.
5. **Plain `flutter build apk --debug`** exits 1 without `--flavor` because of the existing `live`/`demo` flavors; use `--flavor live` or `--flavor demo`.
6. **No release build/signing, device install, or distribution** was performed, per the Phase 2C.3 restrictions.

## 10. Repository state after the task

`git status --porcelain` (this phase's files marked →):

```
 M apps/citizen-mobile/android/app/build.gradle.kts            →
 M apps/citizen-mobile/android/gradle.properties               →
 M apps/citizen-mobile/android/gradle/wrapper/gradle-wrapper.properties →
 M apps/citizen-mobile/android/settings.gradle.kts             →
 M apps/citizen-mobile/lib/models/public_incident.dart          (Phase 2C.2)
 M apps/citizen-mobile/test/globe_contract_test.dart            (Phase 2C.2)
 M apps/citizen-mobile/test/models_test.dart                    (Phase 2C.2)
 M backend/alembic.ini                                          (pre-existing, untouched)
 M backend/app/satellite/identity.py                            (pre-existing, untouched)
 M backend/tests/test_satellite_mpc_stac.py                     (pre-existing, untouched)
?? apps/main-web/.gitignore, apps/rescue-dashboard/.gitignore, artifacts/,
   docs/… (pre-existing) and this report
```

No files were deleted. No database, backend, shared contract, dependency, or Flutter/Dart SDK change was made by this phase. Both APKs remain only in the local build output directory; `artifacts/` was not modified.

## 11. Next authorized step

None. Phase 2C.3 stops here; a future AGP/Gradle 9 upgrade requires separate authorization.
