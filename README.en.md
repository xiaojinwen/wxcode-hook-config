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
│   ├── known_configs_domestic.json   # Domestic known-version table (authoritative)
│   ├── known_configs_play.json       # Play known-version table (authoritative)
│   ├── all_configs_domestic.json     # Domestic merged table (generated)
│   ├── all_configs_play.json         # Play merged table (generated)
│   ├── hook_config_domestic_*.json   # CI-generated domestic per-version configs
│   └── hook_config_play_*.json       # CI-generated Play per-version configs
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

Generated config JSON is saved to `config/`, and **every filename carries its edition** so domestic and Google Play builds are distinguishable at a glance:

| File | Meaning |
|------|---------|
| `hook_config_domestic_<version>.json` | Domestic per-version config (`--edition domestic`, default) |
| `hook_config_play_<version>.json` | Google Play per-version config (`--edition play`) |

```json
{
  "j1": "hm0.j1",
  "c": "cl0.c",
  "a1": "plugin.appbrand.jsapi.auth.i2",
  "a7": "plugin.appbrand.jsapi.auth.m2"
}
```

Writing a config also refreshes `known_configs_<edition>.json` and `all_configs_<edition>.json` (see below).

> Legacy `hook_config_<version>.json` files without an edition prefix are still recognized, but flagged for renaming to `hook_config_domestic_<version>.json`.

## Merged Config (per edition)

| File | Content |
|------|---------|
| `config/all_configs_domestic.json` | All domestic versions |
| `config/all_configs_play.json` | All Google Play versions |
| `config/known_configs_domestic.json` | Domestic known-version table (authoritative) |
| `config/known_configs_play.json` | Play known-version table (authoritative) |

The two editions are kept **completely separate**: domestic uses `plugin.appbrand.jsapi.auth`, Play uses `plugin.type.jsapi.auth`, and they are never mixed.

The layout matches the complete config consumed by the hook side: a top-level `common` block plus one top-level key per version, with method fields omitted whenever they equal the `common` value.

- Sources: `known_configs_<edition>.json` (authoritative) + that edition's `hook_config_<edition>_*.json`
- 4-space indent, versions sorted numerically, LF line endings
- `_note` and other comment fields stay in the known table only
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
# Rebuild both editions (new versions are also appended to the matching known table)
python scripts/merge_configs.py

# Single edition
python scripts/merge_configs.py --edition domestic
python scripts/merge_configs.py --edition play

# Rebuild only, leave the known tables untouched
python scripts/merge_configs.py --no-update-known

# Verify the tables are up to date (exit code 1 when stale)
python scripts/merge_configs.py --check
```

Merge rules (applied per edition):

| Case | Behaviour |
|------|-----------|
| Field conflict between known table and per-version file | Known table wins, a warning is printed |
| Field missing in the known table | Filled from the per-version file |
| New version found in a per-version file | Added to `known_configs_<edition>.json` and its merged table |
| Same version in domestic and Play | Each goes to its own table, no overwrite |
| Invalid version ids such as `hook_config_unknown.json` | Skipped entirely |

> The extract script merges automatically after writing into `config/` (for the edition passed via `--edition`); pass `--no-merge` to disable.

## Config Fields

| Field | Description | Locating Method |
|-------|-------------|-----------------|
| `j1` | Task submitter class | Search for `.d().g(` chained call |
| `c` | Parameter construction class | `new XX.c(str, LinkedList, int, ...)` |
| `a1` | Single-parameter callback (o2 impl) | `new XX(this)` |
| `a7` | Dual-parameter callback (h80/j impl) | `new XX(this, callback)` |

## Known Version Configurations

The domestic table lives in `config/known_configs_domestic.json`; Play lives in `config/known_configs_play.json` (currently 8.0.68: `jj0.k1` / `ei0.c` / `plugin.type.jsapi.auth.l2` / `m2`).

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
  6. Syncs merged tables: appends the version to `known_configs_<edition>.json`, rebuilds and verifies `all_configs_<edition>.json`
  7. Commits all three files and uploads the artifact

### Gitee CI

Located in `.gitee/workflows/`, uses Gitee pipeline format with functionality equivalent to GitHub Actions.

## License

This project is open-sourced under the [MIT](LICENSE) license.
