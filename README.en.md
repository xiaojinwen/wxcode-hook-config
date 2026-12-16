# WeChat Hook Config Extractor

Automatically extract mini-program login Hook config fields (`j1`, `c`, `a1`, `a7`) from WeChat APK, with **scheduled update detection** that triggers extraction automatically when a new version is found.

## Project Structure

```
wxcode_hook_config/
├── .github/workflows/
│   ├── check-wechat-update.yml   # Scheduled update checker workflow
│   └── extract-hook-config.yml   # Hook config extraction workflow
├── scripts/
│   ├── extract_hook_config.py    # Core extraction script (CI-ready)
│   └── merge_configs.py          # Domestic all-version config builder
├── config/
│   ├── known_configs.json        # Known version table (authoritative)
│   ├── all_configs.json          # Domestic all-version config (generated)
│   └── hook_config_*.json        # CI-generated per-version configs
├── .last_apk_url                 # Last successfully extracted APK URL
├── README.md
└── README.en.md
```

## Usage

### Method 1: GitHub Actions (Recommended)

**Manual trigger:**
1. Go to Actions → `提取微信 Hook 配置` → `Run workflow`
2. Enter the version number (e.g., `8.0.76`) and APK download URL
3. Download the `hook-config-xxx` artifact after completion

**Automatic update detection (scheduled):**
- Runs daily at UTC 2:00 (Beijing 10:00) via `check-wechat-update` workflow
- Fetches the [WeChat Android updates page](https://weixin.qq.com/updates?platform=android)
- Locates the "Download Latest Version" link to extract the APK direct URL and version
- Compares with the last successfully extracted URL; triggers config extraction if a new version is found
- Updates the `.last_apk_url` record after successful extraction to avoid duplicates

**Upload APK to trigger:**
1. Go to Actions → `上传微信 APK` → `Run workflow`
2. Enter the APK download URL
3. Automatically triggers the hook config extraction workflow

### Method 2: Local Execution

```bash
# Requires Java 17+ and jadx (auto-downloaded)
export JADX_HOME=tools/jadx

# Fast mode (~30 seconds)
python scripts/extract_hook_config.py wx-8.0.76.apk 8.0.76 --fast --ci

# DEX fallback (skip decompilation, DEX-level search only)
python scripts/extract_hook_config.py wx-8.0.76.apk 8.0.76 --dex-fallback

# Save to a specific file
python scripts/extract_hook_config.py wx-8.0.76.apk 8.0.76 --fast -o output/hook_config_8.0.76.json

# Auto-detect APK version
python scripts/extract_hook_config.py wx-8.0.76.apk --detect-version
```

## Output Format

Generated config JSON is saved to `config/`, split by edition so domestic and Play builds never overwrite each other:

| File | Meaning |
|------|---------|
| `hook_config_domestic_<version>.json` | Domestic build (`--edition domestic`, default) |
| `hook_config_play_<version>.json` | Play build (`--edition play`) |
| `hook_config_<version>.json` | Legacy files without an edition prefix, treated as domestic |

```json
{
  "j1": "hm0.j1",
  "c": "cl0.c",
  "a1": "plugin.appbrand.jsapi.auth.i2",
  "a7": "plugin.appbrand.jsapi.auth.m2"
}
```

Writing a config also refreshes `known_configs.json` and the domestic all-version table `config/all_configs.json` (see below). Play builds are never merged.

## Merged Config (`config/all_configs.json`)

`config/all_configs.json` merges **every** collected domestic version, so consumers need a single file instead of stitching per-version files together.

The layout matches the complete config consumed by the hook side: a top-level `common` block plus one top-level key per version, with method fields omitted whenever they equal the `common` value.

- Sources: `config/known_configs.json` (authoritative) + all `hook_config_domestic_*.json` / legacy `hook_config_<version>.json`
- Domestic only; Play builds use `plugin.type.jsapi.auth` and are excluded
- 4-space indent, versions sorted numerically, LF line endings
- `_note` and other comment fields stay in `known_configs.json` only
- Generated file — **do not edit by hand**

```json
{
    "common": {
        "j1_static_method": "d",
        "j1_instance_method": "g"
    },
    "8.0.49": {
        "j1": "u70.k1",
        "c": "o60.c",
        "a1": "plugin.appbrand.jsapi.auth.b2",
        "a7": "plugin.appbrand.jsapi.auth.f2",
        "j1_instance_method": "f"
    },
    "8.0.81": {
        "j1": "jr0.i1",
        "c": "dq0.c",
        "a1": "plugin.appbrand.jsapi.auth.i2",
        "a7": "plugin.appbrand.jsapi.auth.m2",
        "j1_static_method": "e"
    }
}
```

> `8.0.49` overrides only `j1_instance_method` (`f`), `8.0.81` only `j1_static_method` (`e`); anything equal to `common` is omitted.

Rebuild or verify manually:

```bash
# Rebuild the merged table (new versions are also appended to known_configs.json)
python scripts/merge_configs.py

# Rebuild only the merged table, leave the known table untouched
python scripts/merge_configs.py --no-update-known

# Verify the merged table is up to date (exit code 1 when stale)
python scripts/merge_configs.py --check
```

Merge rules:

| Case | Behaviour |
|------|-----------|
| Field conflict between known table and per-version file | Known table wins, a warning is printed |
| Field missing in known table | Filled from the per-version file |
| New version found in a per-version file | Added to both `known_configs.json` and the merged table |
| `hook_config_play_*.json` (Play build) | Skipped, never merged |
| Invalid version ids such as `hook_config_unknown.json` | Skipped entirely |

> The extract script merges automatically after writing into `config/` (domestic only); pass `--no-merge` to disable.

## Config Fields

| Field | Description | Locating Method |
|-------|-------------|-----------------|
| `j1` | Task submitter class | Search for `.d().g(` chained call |
| `c` | Parameter construction class | `new XX.c(str, LinkedList, int, ...)` |
| `a1` | Single-parameter callback (o2 impl) | `new XX(this)` |
| `a7` | Dual-parameter callback (h80/j impl) | `new XX(this, callback)` |

## Known Version Configurations

| Version | j1 | c | a1 | a7 | Notes |
|---------|-----|-----|-----|-----|-------|
| 8.0.49 | `u70.k1` | `o60.c` | `b2` | `f2` | j1_instance=f |
| 8.0.62 | `of0.j1` | `he0.c` | `h2` | `l2` | |
| 8.0.70 | `yj0.j1` | `ti0.c` | `h2` | `l2` | |
| 8.0.71 | `tk0.j1` | `oj0.c` | `h2` | `l2` | |
| 8.0.72 | `dl0.k1` | `yj0.c` | `h2` | `l2` | |
| 8.0.74 | `gm0.j1` | `bl0.c` | `h2` | `l2` | |
| 8.0.76 | `hm0.j1` | `cl0.c` | `i2` | `m2` | Obfuscation shift! |
| 8.0.77 | `ho0.j1` | `cn0.c` | `i2` | `m2` | j1_static=e |
| 8.0.78 | `gp0.j1` | `bo0.c` | `i2` | `m2` | j1_static=e |
| 8.0.79 | `pp0.i1` | `ko0.c` | `i2` | `m2` | j1_static=e, j1 class renamed to i1 |
| 8.0.80 | `zp0.j1` | `uo0.c` | `i2` | `m2` | j1_static=e |
| 8.0.81 | `jr0.i1` | `dq0.c` | `i2` | `m2` | j1_static=e, j1 class renamed to i1 |

> **8.0.76 Note**: h2/l2 underwent an obfuscation shift and are no longer login callback implementations.
> - h2 → 2-param constructor, no longer a1 (o2 callback)
> - l2 → Parcelable.Creator, no longer a7 (dual-param callback)
> - i2 → New a1 (single-param o2 callback, `new i2(this)`)
> - m2 → New a7 (dual-param callback, `new m2(this, o2)`)

> **Since 8.0.77**: the static method on `j1` changed from `d()` to `e()`, i.e. `ho0.j1.e().g(...)`;
> in 8.0.79 / 8.0.81 the `j1` class itself is renamed from `j1` to `i1` (`pp0.i1`, `jr0.i1`) while the call chain stays the same.

## Multi-Platform Sync

This repository supports dual-platform push to both **Gitee** and **GitHub**.

### Remote Configuration

| Remote | URL |
|--------|-----|
| `origin` | GitHub: `https://github.com/xiaojinwen/wxcode-hook-config.git` |
| `gitee` | Gitee: `https://gitee.com/xiaojinwen/wxcode-hook-config.git` |

`origin` has two `pushurl` entries configured; a plain `git push` automatically pushes to both GitHub and Gitee simultaneously.

### Sync Scripts

```bash
# Batch (Windows CMD)
scripts\sync-to-both.bat

# PowerShell (Windows / Linux / macOS)
pwsh scripts/sync-to-both.ps1
```

Scripts push to GitHub and Gitee sequentially; failure on one platform does not affect the other. Suitable for unstable network conditions.

### Manual Sync

```bash
# Push current branch to both platforms
git push origin master
git push gitee master

# Or use a single git push (auto-dual-send via pushurl: GitHub → Gitee)
git push
```

> ⚠ **Before first push**, ensure the GitHub repository `xiaojinwen/wxcode-hook-config` has been created and you have push access.

## CI Environment

### GitHub Actions

Located in `.github/workflows/`, includes two workflows:

**1. `check-wechat-update.yml` — Scheduled update checker**
- Trigger: Daily at UTC 2:00 (Beijing 10:00) + manual trigger
- Fetches the WeChat official update page and extracts the "Download Latest Version" link
- Compares with `.last_apk_url`; triggers extraction workflow if a new version is detected
- Updates `.last_apk_url` record and commits it to the repository on success

**2. `extract-hook-config.yml` — Hook config extraction**
- Trigger: Manual trigger / invoked by check-wechat-update
- Inputs: `apk_url`, `version` (optional, auto-detected), `edition` (`domestic` / `play`), `package_format` (`auto`/`apk`/`apks`; APKS extracts `base.apk`)
- Automatically:
  1. Installs Python 3.11 + Java 17
  2. Downloads jadx 1.5.5
  3. Fetches APK from URL or artifacts
  4. Fast decompiles the target package (~30 seconds)
  5. Extracts config into `config/hook_config_<edition>_<version>.json`
  6. Syncs merged config: appends the version to `known_configs.json`, rebuilds and verifies `config/all_configs.json`
  7. Commits all three files and uploads the artifact

### Gitee CI

Located in `.gitee/workflows/`, uses Gitee pipeline format with functionality equivalent to GitHub Actions.

## License

This project is open-sourced under the [MIT](LICENSE) license.
