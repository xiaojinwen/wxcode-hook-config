# 微信 Hook 配置提取工具

从微信 APK 自动提取小程序登录 Hook 配置项（`j1`, `c`, `a1`, `a7`），并支持**定时检查微信更新**，发现新版本后自动触发提取。

## 目录结构

```
wxcode_hook_config/
├── .github/workflows/
│   ├── check-wechat-update.yml   # 定时检查更新 workflow
│   └── extract-hook-config.yml   # 提取 Hook 配置 workflow
├── scripts/
│   ├── extract_hook_config.py    # 核心提取脚本（CI 适配）
│   └── merge_configs.py          # 国内全量配置合并脚本
├── config/
│   ├── known_configs_domestic.json   # 国内版已知版本表（权威源）
│   ├── known_configs_play.json       # Play 版已知版本表（权威源）
│   ├── all_configs_domestic.json     # 国内版全量表（自动合并生成）
│   ├── all_configs_play.json         # Play 版全量表（自动合并生成）
│   ├── hook_config_domestic_*.json   # CI 生成的国内版单版本配置
│   └── hook_config_play_*.json       # CI 生成的 Play 版单版本配置
├── .last_apk_url                 # 上次成功提取的 APK 链接记录
├── README.md
└── README.en.md
```

## 使用方式

### 方式一：GitHub Actions（推荐）

**手动触发提取：**
1. 打开 Actions → `提取微信 Hook 配置` → `Run workflow`
2. 填写版本号（如 `8.0.76`）和 APK 下载链接
3. 运行完成后下载 `hook-config-xxx` artifact

**自动检测更新（定时任务）：**
- 每天 UTC 2:00（北京时间 10:00），`check-wechat-update` workflow 自动运行
- 抓取 [微信 Android 更新页面](https://weixin.qq.com/updates?platform=android)
- 定位到「下载最新版本」链接，提取 APK 直链和版本号
- 与上次提取过的链接对比，如有新版本则自动触发 `提取微信 Hook 配置` workflow
- 提取成功后更新 `.last_apk_url` 记录，避免重复提取

**直接上传 APK 触发：**
1. 打开 Actions → `上传微信 APK` → `Run workflow`
2. 填写 APK 下载链接
3. 自动触发配置提取 workflow

### 方式二：本地运行

```bash
# 需要 Java 17+ 和 jadx（自动下载）
export JADX_HOME=tools/jadx

# 快速模式（30 秒）
python scripts/extract_hook_config.py wx-8.0.76.apk 8.0.76 --fast --ci

# DEX 兜底（跳过反编译，仅 DEX 级别搜索）
python scripts/extract_hook_config.py wx-8.0.76.apk 8.0.76 --dex-fallback

# 保存到指定文件
python scripts/extract_hook_config.py wx-8.0.76.apk 8.0.76 --fast -o output/hook_config_8.0.76.json

# 自动检测 APK 版本号
python scripts/extract_hook_config.py wx-8.0.76.apk --detect-version
```

## 输出格式

生成的配置 JSON 保存在 `config/` 下，**所有文件名都带发行版标识**，国内版与 Google Play 版一眼可分：

| 文件 | 说明 |
|------|------|
| `hook_config_domestic_<版本>.json` | 国内版单版本配置（`--edition domestic`，默认） |
| `hook_config_play_<版本>.json` | Google Play 版单版本配置（`--edition play`） |

```json
{
  "j1": "hm0.j1",
  "c": "cl0.c",
  "a1": "plugin.appbrand.jsapi.auth.i2",
  "a7": "plugin.appbrand.jsapi.auth.m2"
}
```

写入后会自动同步 `known_configs_<发行版>.json` 与全量表 `all_configs_<发行版>.json`（见下节）。

> 早期无发行版前缀的 `hook_config_<版本>.json` 仍可识别，但会提示重命名为 `hook_config_domestic_<版本>.json`。

## 全量配置表（国内版 / Google Play 版）

| 文件 | 内容 |
|------|------|
| `config/all_configs_domestic.json` | 国内版全部历史版本 |
| `config/all_configs_play.json` | Google Play 版全部历史版本 |
| `config/known_configs_domestic.json` | 国内版已知版本表（权威源） |
| `config/known_configs_play.json` | Play 版已知版本表（权威源） |

两个发行版**完全分开**：国内版包路径为 `plugin.appbrand.jsapi.auth`，Play 版为 `plugin.type.jsapi.auth`，绝不混表。

格式与 Hook 侧使用的完整配置一致：顶层 `common` 放公共字段，各版本号直接作为顶层键，与 `common` 同值的方法字段省略不写。

- 来源：`known_configs_<发行版>.json`（权威源）+ 同发行版的 `hook_config_<发行版>_*.json`
- 4 空格缩进、版本按数值升序（`8.0.9` 不会排到 `8.0.10` 之后）、LF 换行
- `_note` 等注释字段只保留在已知表，不进入全量表
- 文件由脚本生成，**请勿手工编辑**

`all_configs_domestic.json` 示例：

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

`all_configs_play.json` 示例：

```json
{
    "common": {
        "j1_static_method": "d",
        "j1_instance_method": "g"
    },
    "8.0.68": {
        "j1": "jj0.k1",
        "c": "ei0.c",
        "a1": "com.tencent.mm.plugin.type.jsapi.auth.l2",
        "a7": "com.tencent.mm.plugin.type.jsapi.auth.m2"
    }
}
```

> `8.0.49` 只覆盖 `j1_instance_method`（`f`），`8.0.81` 只覆盖 `j1_static_method`（`e`）；其余与 `common` 相同的字段一律省略。

手动重建 / 校验：

```bash
# 重建两个发行版的全量表（新版本同时补入对应已知表）
python scripts/merge_configs.py

# 只处理一个发行版
python scripts/merge_configs.py --edition domestic
python scripts/merge_configs.py --edition play

# 只重建全量表，不改动已知版本表
python scripts/merge_configs.py --no-update-known

# 校验全量表是否为最新（过期返回 1，可用于 CI / 提交前检查）
python scripts/merge_configs.py --check
```

合并规则（按发行版各自独立执行）：

| 场景 | 处理方式 |
|------|----------|
| 已知表与分版本文件字段冲突 | 以已知版本表为准，脚本打印告警 |
| 已知表缺失的字段 | 由分版本文件补全 |
| 分版本文件出现新版本 | 自动补入 `known_configs_<发行版>.json` 与对应全量表 |
| 国内版与 Play 版同名版本 | 各进各的表，互不覆盖 |
| `hook_config_unknown.json` 等非法版本号 | 跳过，不进入任何表 |

> 提取脚本默认在写入 `config/` 后自动执行合并（按本次 `--edition`）；使用 `--no-merge` 可关闭。

## 配置项说明

| 字段 | 说明 | 定位方式 |
|------|------|----------|
| `j1` | 任务提交器类 | 搜索 `.d().g(` 链式调用 |
| `c` | 参数构造类 | `new XX.c(str, LinkedList, int, ...)` |
| `a1` | 单参回调（o2 实现） | `new XX(this)` |
| `a7` | 双参回调（h80/j 实现） | `new XX(this, callback)` |

## 已知版本配置

国内版下表维护在 `config/known_configs_domestic.json`，Play 版维护在 `config/known_configs_play.json`（当前 8.0.68：`jj0.k1` / `ei0.c` / `plugin.type.jsapi.auth.l2` / `m2`）。

| 版本 | j1 | c | a1 | a7 | 备注 |
|------|-----|-----|-----|-----|------|
| 8.0.49 | `u70.k1` | `o60.c` | `b2` | `f2` | j1_instance=f |
| 8.0.62 | `of0.j1` | `he0.c` | `h2` | `l2` | |
| 8.0.70 | `yj0.j1` | `ti0.c` | `h2` | `l2` | |
| 8.0.71 | `tk0.j1` | `oj0.c` | `h2` | `l2` | |
| 8.0.72 | `dl0.k1` | `yj0.c` | `h2` | `l2` | |
| 8.0.74 | `gm0.j1` | `bl0.c` | `h2` | `l2` | |
| 8.0.76 | `hm0.j1` | `cl0.c` | `i2` | `m2` | 混淆位移！ |
| 8.0.77 | `ho0.j1` | `cn0.c` | `i2` | `m2` | j1_static=e |
| 8.0.78 | `gp0.j1` | `bo0.c` | `i2` | `m2` | j1_static=e |
| 8.0.79 | `pp0.i1` | `ko0.c` | `i2` | `m2` | j1_static=e，j1 类名改 i1 |
| 8.0.80 | `zp0.j1` | `uo0.c` | `i2` | `m2` | j1_static=e |
| 8.0.81 | `jr0.i1` | `dq0.c` | `i2` | `m2` | j1_static=e，j1 类名改 i1 |

> **8.0.76 注意**: h2/l2 发生了混淆位移，不再是登录回调实现。
> - h2 → 2 参构造，不再是 a1(o2 回调)
> - l2 → Parcelable.Creator，不再是 a7(双参回调)
> - i2 → 新的 a1（单参 o2 回调，`new i2(this)`）
> - m2 → 新的 a7（双参回调，`new m2(this, o2)`）

> **8.0.77 起**: `j1` 的静态方法由 `d()` 变为 `e()`，即调用链为 `ho0.j1.e().g(...)`；
> 8.0.79 / 8.0.81 的 `j1` 类名从 `j1` 变成了 `i1`（`pp0.i1`、`jr0.i1`），方法链不变。

## 多平台同步

本仓库同时支持 **Gitee** 和 **GitHub** 双平台提交和 CI。

### 远程仓库配置

| 远程名 | 地址 |
|--------|------|
| `origin` | GitHub: `https://github.com/xiaojinwen/wxcode-hook-config.git` |
| `gitee` | Gitee: `https://gitee.com/xiaojinwen/wxcode-hook-config.git` |

`origin` 已配置两个 `pushurl`，直接 `git push` 会自动同时推送到 GitHub 和 Gitee。

### 一键同步脚本

```bash
# 批处理（Windows CMD）
scripts\sync-to-both.bat

# PowerShell（Windows / Linux / macOS）
pwsh scripts/sync-to-both.ps1
```

脚本会依次推送到 GitHub 和 Gitee，任一失败不影响另一平台，适合网络不稳定场景。

### 手动操作

```bash
# 推送当前分支到两个平台
git push origin master
git push gitee master

# 或者直接 git push（利用 pushurl 自动双发：GitHub → Gitee）
git push
```

> ⚠ **首次推送前**，请确保 GitHub 仓库 `xiaojinwen/wxcode-hook-config` 已创建且有推送权限。

## CI 环境

### GitHub Actions

位于 `.github/workflows/`，包含两个 workflow：

**1. `check-wechat-update.yml` — 定时检查微信更新**
- 触发：每天 UTC 2:00（北京时间 10:00）+ 手动触发
- 抓取微信官方更新页面，提取「下载最新版本」链接
- 与 `.last_apk_url` 对比，检测到新版本时自动触发提取 workflow
- 提取成功后更新 `.last_apk_url` 记录并提交到仓库

**2. `extract-hook-config.yml` — 提取 Hook 配置**
- 触发：手动触发 / 被 check-wechat-update 调用
- 参数：`apk_url`、`version`（可留空自动识别）、`edition`（`domestic` 国内版 / `play` Play 版）、`package_format`（`auto`/`apk`/`apks`，APKS 会自动取 `base.apk`）
- 运行时自动：
  1. 安装 Python 3.11 + Java 17
  2. 下载 jadx 1.5.5
  3. 从 URL 或 artifacts 获取 APK
  4. 快速反编译目标包（仅 30 秒）
  5. 提取配置写入 `config/hook_config_<发行版>_<版本>.json`
  6. 同步全量表：新版本补入 `known_configs_<发行版>.json`，重建并校验 `all_configs_<发行版>.json`
  7. 三份配置一起提交到仓库，并上传 artifact

### Gitee CI

位于 `.gitee/workflows/`，使用 Gitee 流水线格式，功能与 GitHub Actions 一致。

## 许可证

本项目基于 [MIT](LICENSE) 许可证开源。
