#!/usr/bin/env python3
"""
微信 Hook 配置合并工具

把「人工维护的已知版本表」与「流水线每次提取生成的分版本配置」按发行版合并成全量配置表。
国内版与 Google Play 版包路径不同（plugin.appbrand / plugin.type），必须分开成表、分开命名。

文件命名（全部带发行版标识）：

  known_configs_<edition>.json          人工维护的已知版本表（权威源）
  hook_config_<edition>_<版本>.json     流水线提取生成的分版本配置
  all_configs_<edition>.json            合并生成的全量配置表

  edition: domestic = 国内版，play = Google Play 版

输出格式与 Hook 侧使用的完整配置一致：顶层 `common` 放公共字段，
各版本号直接作为顶层键；与 common 同值的方法字段省略不写（稀疏格式）。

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
      }
  }

合并规则：
  - 按发行版独立合并，国内版与 Play 版绝不混表；
  - 已知版本表为权威源，字段优先；分版本文件只补缺失字段，
    与已知表冲突时保留已知表的值并告警；
  - 版本号按数值排序（8.0.9 < 8.0.10）；
  - `_note` 等下划线开头的注释字段只留在已知表，不进入全量表。

用法:
  python scripts/merge_configs.py                     # 重建国内版 + Play 版全量表
  python scripts/merge_configs.py --edition domestic   # 只处理一个发行版
  python scripts/merge_configs.py --no-update-known    # 不改动已知版本表
  python scripts/merge_configs.py --check              # 校验全量表是否为最新（过期返回 1）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ============================================================
# 路径与常量
# ============================================================
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
DEFAULT_CONFIG_DIR = PROJECT_DIR / "config"

EDITIONS = ("domestic", "play")
EDITION_NAMES = {"domestic": "国内版", "play": "Google Play 版"}

LEGACY_KNOWN = "known_configs.json"  # 旧版无发行版前缀的已知表，按国内版处理
LEGACY_EDITION = "domestic"

HOOK_PKG = "plugin.appbrand.jsapi.auth"
CLASS_FIELDS = ("j1", "c", "a1", "a7")
METHOD_FIELDS = ("j1_static_method", "j1_instance_method")
DEFAULTS = {"j1_static_method": "d", "j1_instance_method": "g"}

MERGED_INDENT = 4  # 与 Hook 侧完整配置保持一致
KNOWN_INDENT = 2

HOOK_EDITION_RE = re.compile(
    r"^hook_config_(?P<edition>domestic|play)_(?P<version>\d+(?:\.\d+)+)$"
)
HOOK_LEGACY_RE = re.compile(r"^hook_config_(?P<version>\d+(?:\.\d+)+)$")


def known_path(config_dir: Path, edition: str) -> Path:
    return Path(config_dir) / f"known_configs_{edition}.json"


def merged_path(config_dir: Path, edition: str) -> Path:
    return Path(config_dir) / f"all_configs_{edition}.json"


# ============================================================
# 基础工具
# ============================================================
def version_key(value: str) -> Tuple[int, ...]:
    """版本号转可比较元组，避免字符串排序导致 8.0.9 > 8.0.10"""
    return tuple(int(seg) if seg.isdigit() else 0 for seg in value.split("."))


def is_version(value: str) -> bool:
    """是否为合法版本号（排除 unknown 等占位值）"""
    return bool(re.fullmatch(r"\d+(?:\.\d+)+", value or ""))


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def dump_json(data: Dict[str, Any], indent: int = KNOWN_INDENT) -> str:
    """统一输出：指定缩进 + 中文不转义 + 末尾换行"""
    return json.dumps(data, indent=indent, ensure_ascii=False) + "\n"


def write_text(path: Path, text: str) -> None:
    """按 LF 写入，避免 Windows 下被转成 CRLF 污染仓库 diff"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _full_class(value: Any) -> Any:
    """a1/a7 写成短类名时补全包路径（仅国内版默认包）"""
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value or "." in value:
        return value
    return f"{HOOK_PKG}.{value}"


def _known_entry(raw: Dict[str, Any]) -> Dict[str, Any]:
    """写入已知表的条目：保留稀疏写法，只补全 a1/a7 包路径、剔除空值"""
    entry: Dict[str, Any] = {}
    for key, val in raw.items():
        if key in ("a1", "a7"):
            val = _full_class(val)
        if val in (None, ""):
            continue
        entry[key] = val
    return entry


def delivery_entry(raw: Dict[str, Any], common: Dict[str, Any]) -> Dict[str, Any]:
    """
    生成交付格式的单版本条目：
      j1 / c / a1 / a7 原样保留；
      方法字段与 common 同值时省略，避免每个版本重复；
      下划线开头的注释字段（如 _note）不进入交付文件。
    """
    entry: Dict[str, Any] = {}
    for key in CLASS_FIELDS:
        val = _full_class(raw.get(key))
        if val:
            entry[key] = val
    for key in METHOD_FIELDS:
        val = raw.get(key)
        if val and val != common.get(key):
            entry[key] = val
    return entry


def scan_hook_files(config_dir: Path) -> Dict[str, Any]:
    """
    扫描 config/hook_config_*.json，按发行版归类。

    Returns:
        {
          "versions": {edition: {版本: 配置}},
          "files":    {edition: [采用的文件名]},
          "legacy":   [缺少发行版标识的旧文件名],
          "skipped":  [命名不合规 / 解析失败的文件名],
        }
    """
    versions: Dict[str, Dict[str, Dict[str, Any]]] = {e: {} for e in EDITIONS}
    files: Dict[str, List[str]] = {e: [] for e in EDITIONS}
    legacy: List[str] = []
    skipped: List[str] = []

    for path in sorted(Path(config_dir).glob("hook_config_*.json")):
        m = HOOK_EDITION_RE.match(path.stem)
        if m:
            edition, version = m.group("edition"), m.group("version")
        else:
            m = HOOK_LEGACY_RE.match(path.stem)
            if not m:
                skipped.append(path.name)
                continue
            edition, version = LEGACY_EDITION, m.group("version")
            legacy.append(path.name)

        try:
            data = load_json(path)
        except (OSError, json.JSONDecodeError):
            skipped.append(path.name)
            continue

        entry = data.get(version)
        if not isinstance(entry, dict):
            # 兼容扁平结构（直接是 j1/c/a1/a7）
            entry = data if any(k in data for k in CLASS_FIELDS) else None
        if not isinstance(entry, dict):
            skipped.append(path.name)
            continue

        versions[edition][version] = entry
        files[edition].append(path.name)

    return {"versions": versions, "files": files, "legacy": legacy, "skipped": skipped}


# ============================================================
# 单发行版合并
# ============================================================
def sync_edition(
    config_dir: Path,
    edition: str,
    scanned: Dict[str, Any],
    update_known: bool = True,
    write: bool = True,
    verbose: bool = False,
) -> Dict[str, Any]:
    """合并单个发行版：已知表 + 分版本文件 -> all_configs_<edition>.json"""
    config_dir = Path(config_dir)
    k_path = known_path(config_dir, edition)
    m_path = merged_path(config_dir, edition)
    label = EDITION_NAMES.get(edition, edition)

    # 兼容旧的无前缀已知表：仅在 domestic 且新文件不存在时兜底
    if not k_path.exists() and edition == LEGACY_EDITION:
        legacy_known = config_dir / LEGACY_KNOWN
        if legacy_known.exists():
            k_path = legacy_known
            if verbose:
                print(f"  [WARN] {label}: 使用旧文件 {LEGACY_KNOWN}，"
                      f"建议重命名为 known_configs_{edition}.json")

    known: Dict[str, Any] = load_json(k_path) if k_path.exists() else {}
    known_versions: Dict[str, Dict[str, Any]] = {
        ver: cfg
        for ver, cfg in (known.get("versions") or {}).items()
        if is_version(ver) and isinstance(cfg, dict)
    }

    hook_versions: Dict[str, Dict[str, Any]] = scanned["versions"].get(edition, {})
    original_known = set(known_versions)

    # 已知表优先，分版本文件补缺
    all_versions: Dict[str, Dict[str, Any]] = {v: dict(c) for v, c in known_versions.items()}
    conflicts: List[Tuple[str, str, Any, Any]] = []
    for version, cfg in hook_versions.items():
        if version in all_versions:
            for key, val in cfg.items():
                current = all_versions[version].get(key)
                if current in (None, ""):
                    all_versions[version][key] = val
                elif key in CLASS_FIELDS and _full_class(current) != _full_class(val):
                    # 比较前先补全包路径，避免短类名被误判为冲突
                    conflicts.append((version, key, current, val))
        else:
            all_versions[version] = dict(cfg)

    # 新版本回写已知表（仅写规范命名的文件，避免误改旧文件）
    added: List[str] = []
    canonical_known = k_path.name == f"known_configs_{edition}.json"
    if update_known:
        for version, cfg in hook_versions.items():
            if version not in known_versions:
                known_versions[version] = _known_entry(cfg)
                added.append(version)
                if write:
                    print(f"  [OK]   known_configs_{edition}.json 新增版本 {version}")

        if added and write and canonical_known:
            known["versions"] = {
                v: known_versions[v] for v in sorted(known_versions, key=version_key)
            }
            write_text(k_path, dump_json(known, KNOWN_INDENT))

    # 公共字段：已知表的 common 可覆盖默认值
    common: Dict[str, Any] = dict(DEFAULTS)
    common.update({k: v for k, v in (known.get("common") or {}).items() if v})

    ordered = sorted(all_versions, key=version_key)

    # 完全没有配置且目标文件尚不存在时，不生成空表
    if not ordered and not m_path.exists():
        return {
            "edition": edition, "path": m_path, "text": None, "count": 0,
            "latest": None, "added_to_known": added, "conflicts": conflicts,
            "files": scanned["files"].get(edition, []),
        }

    merged: Dict[str, Any] = {"common": {k: common[k] for k in METHOD_FIELDS}}
    for version in ordered:
        merged[version] = delivery_entry(all_versions[version], common)

    text = dump_json(merged, MERGED_INDENT)
    if write:
        write_text(m_path, text)

    if verbose:
        for version in ordered:
            source = f"known_configs_{edition}.json" if version in original_known else "hook_config"
            print(f"  [INFO] {label} {version:<10} <- {source}")
        for version, key, old, new in conflicts:
            print(f"  [WARN] {label} {version} 的 {key} 与已知表不一致: "
                  f"已知={old} 提取={new}")

    return {
        "edition": edition,
        "path": m_path,
        "text": text,
        "count": len(ordered),
        "latest": ordered[-1] if ordered else None,
        "added_to_known": added,
        "conflicts": conflicts,
        "files": scanned["files"].get(edition, []),
    }


def sync(
    config_dir: Path = DEFAULT_CONFIG_DIR,
    editions: Tuple[str, ...] = EDITIONS,
    update_known: bool = True,
    write: bool = True,
    verbose: bool = False,
) -> Dict[str, Any]:
    """按发行版合并，返回 {"editions": {edition: 结果}, "legacy": [...], "skipped": [...]}"""
    scanned = scan_hook_files(config_dir)
    results = {
        edition: sync_edition(
            config_dir, edition, scanned,
            update_known=update_known, write=write, verbose=verbose,
        )
        for edition in editions
    }
    return {"editions": results, "legacy": scanned["legacy"], "skipped": scanned["skipped"]}


# ============================================================
# 主入口
# ============================================================
def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="按发行版合并微信 Hook 全量配置（国内版 / Google Play 版）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config-dir", default=str(DEFAULT_CONFIG_DIR),
                        help="config 目录（默认 config/）")
    parser.add_argument("--edition", choices=["all", *EDITIONS], default="all",
                        help="发行版：domestic=国内版，play=Google Play 版，all=全部")
    parser.add_argument("--no-update-known", action="store_true",
                        help="只重建全量表，不把新版本写回已知表")
    parser.add_argument("--check", action="store_true",
                        help="只校验全量表是否为最新，过期返回非 0")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")
    args = parser.parse_args()

    config_dir = Path(args.config_dir)
    if not config_dir.exists():
        print(f"  [ERR]  config 目录不存在: {config_dir}", file=sys.stderr)
        return 1

    editions = EDITIONS if args.edition == "all" else (args.edition,)
    result = sync(
        config_dir=config_dir,
        editions=editions,
        update_known=not args.no_update_known and not args.check,
        write=not args.check,
        verbose=args.verbose,
    )
    editions_result: Dict[str, Dict[str, Any]] = result["editions"]

    if args.check:
        stale: List[str] = []
        for res in editions_result.values():
            path: Path = res["path"]
            if res["text"] is None:
                continue
            existing = path.read_text(encoding="utf-8") if path.exists() else ""
            if existing != res["text"]:
                stale.append(path.name)
        if stale:
            print(f"  [ERR]  {', '.join(stale)} 不是最新，"
                  f"请运行: python scripts/merge_configs.py", file=sys.stderr)
            return 1
        summary = "，".join(
            f"{r['path'].name}={r['count']}" for r in editions_result.values()
            if r["text"] is not None
        )
        print(f"  [OK]   全量配置已是最新（{summary} 个版本）")
        return 0

    for edition, res in editions_result.items():
        label = EDITION_NAMES.get(edition, edition)
        if res["text"] is None:
            print(f"  [INFO] {label}: 暂无配置，未生成 {res['path'].name}")
            continue
        print(f"  [OK]   {res['path'].name}（{label}）")
        print(f"         {res['count']} 个版本，最新 {res['latest'] or '(空)'}，"
              f"来源 {len(res['files'])} 个分版本文件 + known_configs_{edition}.json")
        if res["added_to_known"]:
            print(f"         已知表新增: {', '.join(res['added_to_known'])}")

    for name in result["legacy"]:
        print(f"  [WARN] {name} 缺少发行版标识，建议重命名为 "
              f"hook_config_domestic_<版本>.json")
    for name in result["skipped"]:
        print(f"  [WARN] 跳过 {name}（命名不合规或解析失败）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
