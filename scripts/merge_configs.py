#!/usr/bin/env python3
"""
微信 Hook 配置合并工具

把「人工维护的已知版本表」config/known_configs.json 与「流水线每次提取生成的分版本配置」
config/hook_config_*.json 合并成一份国内版全量配置表 config/all_configs.json。

分版本文件名约定（由 extract_hook_config.py 生成）：
  hook_config_domestic_8.0.81.json   国内版
  hook_config_play_8.0.68.json       Play 版（不进入国内全量表）
  hook_config_8.0.76.json            早期无发行版前缀的文件，按国内版处理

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
  - 只合并国内版（domestic）配置，Play 版包路径不同，绝不混入；
  - known_configs.json 为权威源，字段优先；分版本文件只补缺失字段，
    与已知表冲突时保留已知表的值并告警；
  - 版本号按数值排序（8.0.9 < 8.0.10）；
  - `_note` 等下划线开头的注释字段只留在 known_configs.json，不进入全量表。

用法:
  python scripts/merge_configs.py                     # 同步已知表 + 重建全量表（流水线默认）
  python scripts/merge_configs.py --no-update-known   # 只重建全量表，不改动已知表
  python scripts/merge_configs.py --check             # 校验全量表是否为最新（过期返回 1）
  python scripts/merge_configs.py -o other.json -v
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

KNOWN_FILENAME = "known_configs.json"
MERGED_FILENAME = "all_configs.json"
HOOK_GLOB = "hook_config_*.json"

# hook_config[_<edition>]_<version>.json
HOOK_NAME_RE = re.compile(
    r"^hook_config_(?:(?P<edition>domestic|play)_)?(?P<version>\d+(?:\.\d+)+)$"
)
MERGED_EDITION = "domestic"  # 全量表只收国内版
LEGACY_EDITION = "domestic"  # 无前缀的旧文件按国内版处理

HOOK_PKG = "plugin.appbrand.jsapi.auth"
CLASS_FIELDS = ("j1", "c", "a1", "a7")
METHOD_FIELDS = ("j1_static_method", "j1_instance_method")
DEFAULTS = {"j1_static_method": "d", "j1_instance_method": "g"}

MERGED_INDENT = 4  # 与 Hook 侧完整配置保持一致
KNOWN_INDENT = 2


# ============================================================
# 基础工具
# ============================================================
def version_key(value: str) -> Tuple[int, ...]:
    """版本号转可比较元组，避免字符串排序导致 8.0.9 > 8.0.10"""
    return tuple(int(seg) if seg.isdigit() else 0 for seg in value.split("."))


def is_version(value: str) -> bool:
    """是否为合法版本号（排除 unknown 等占位值）"""
    return bool(re.fullmatch(r"\d+(?:\.\d+)+", value or ""))


def parse_hook_filename(stem: str) -> Optional[Tuple[str, str]]:
    """hook_config[_edition]_version -> (edition, version)，不合规返回 None"""
    m = HOOK_NAME_RE.match(stem)
    if not m:
        return None
    return (m.group("edition") or LEGACY_EDITION), m.group("version")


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
    """a1/a7 写成短类名时补全包路径"""
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value or "." in value:
        return value
    return f"{HOOK_PKG}.{value}"


def _known_entry(raw: Dict[str, Any]) -> Dict[str, Any]:
    """写入 known_configs.json 的条目：保留稀疏写法，只补全 a1/a7 包路径、剔除空值"""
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


def collect_hook_configs(config_dir: Path) -> Tuple[Dict[str, Dict[str, Any]], List[str], List[str]]:
    """
    扫描 config/hook_config_*.json。

    Returns:
        (国内版 {版本: 配置}, 采用的文件名, 跳过的文件名[Play 版/非法命名])
    """
    found: Dict[str, Dict[str, Any]] = {}
    files: List[str] = []
    skipped: List[str] = []

    for path in sorted(config_dir.glob(HOOK_GLOB)):
        parsed = parse_hook_filename(path.stem)
        if not parsed:
            skipped.append(path.name)
            continue
        edition, version = parsed
        if edition != MERGED_EDITION:
            skipped.append(path.name)
            continue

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

        found[version] = entry
        files.append(path.name)

    return found, files, skipped


# ============================================================
# 合并主流程
# ============================================================
def sync(
    config_dir: Path = DEFAULT_CONFIG_DIR,
    output: Optional[Path] = None,
    update_known: bool = True,
    write: bool = True,
    verbose: bool = False,
) -> Dict[str, Any]:
    """
    同步已知表并构建全量表。

    Args:
        config_dir:   config 目录
        output:       全量表输出路径（默认 config/all_configs.json）
        update_known: 是否把分版本文件中的新版本补进 known_configs.json
        write:        False 时只构建不落盘（--check 用）
        verbose:      打印每个版本的来源细节

    返回:
        {"path", "text", "count", "latest", "added_to_known",
         "hook_files", "skipped_files", "conflicts"}
    """
    config_dir = Path(config_dir)
    known_path = config_dir / KNOWN_FILENAME
    merged_path = Path(output) if output else config_dir / MERGED_FILENAME

    known: Dict[str, Any] = load_json(known_path) if known_path.exists() else {}
    known_versions: Dict[str, Dict[str, Any]] = {
        ver: cfg
        for ver, cfg in (known.get("versions") or {}).items()
        if is_version(ver) and isinstance(cfg, dict)
    }

    hook_versions, hook_files, skipped_files = collect_hook_configs(config_dir)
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

    # 新版本回写已知表
    added: List[str] = []
    if update_known:
        for version, cfg in hook_versions.items():
            if version not in known_versions:
                known_versions[version] = _known_entry(cfg)
                added.append(version)
                if write:
                    print(f"  [OK]   known_configs.json 新增版本 {version}")

        if added and write:
            known["versions"] = {
                v: known_versions[v] for v in sorted(known_versions, key=version_key)
            }
            write_text(known_path, dump_json(known, KNOWN_INDENT))

    # 公共字段：known_configs.json 的 common 可覆盖默认值
    common: Dict[str, Any] = dict(DEFAULTS)
    common.update({k: v for k, v in (known.get("common") or {}).items() if v})

    ordered = sorted(all_versions, key=version_key)
    merged: Dict[str, Any] = {"common": {k: common[k] for k in METHOD_FIELDS}}
    for version in ordered:
        merged[version] = delivery_entry(all_versions[version], common)

    text = dump_json(merged, MERGED_INDENT)
    if write:
        write_text(merged_path, text)

    if verbose:
        for version in ordered:
            source = "known_configs.json" if version in original_known else "hook_config"
            print(f"  [INFO] {version:<10} <- {source}")
        for name in skipped_files:
            print(f"  [INFO] 跳过 {name}（非国内版或命名不合规）")
        for version, key, old, new in conflicts:
            print(f"  [WARN] {version} 的 {key} 与已知表不一致: 已知={old} 提取={new}")

    return {
        "path": merged_path,
        "text": text,
        "count": len(ordered),
        "latest": ordered[-1] if ordered else None,
        "added_to_known": added,
        "hook_files": hook_files,
        "skipped_files": skipped_files,
        "conflicts": conflicts,
    }


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="合并微信（国内版）全量 Hook 配置",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config-dir", default=str(DEFAULT_CONFIG_DIR),
                        help="config 目录（默认 config/）")
    parser.add_argument("--output", "-o", default=None,
                        help="全量表输出路径（默认 config/all_configs.json）")
    parser.add_argument("--no-update-known", action="store_true",
                        help="只重建全量表，不把新版本写回 known_configs.json")
    parser.add_argument("--check", action="store_true",
                        help="只校验全量表是否为最新，过期返回非 0")
    parser.add_argument("--verbose", "-v", action="store_true", help="详细输出")
    args = parser.parse_args()

    config_dir = Path(args.config_dir)
    if not config_dir.exists():
        print(f"  [ERR]  config 目录不存在: {config_dir}", file=sys.stderr)
        return 1

    result = sync(
        config_dir=config_dir,
        output=Path(args.output) if args.output else None,
        update_known=not args.no_update_known and not args.check,
        write=not args.check,
        verbose=args.verbose,
    )

    merged_path: Path = result["path"]

    if args.check:
        existing = merged_path.read_text(encoding="utf-8") if merged_path.exists() else ""
        if existing != result["text"]:
            print(f"  [ERR]  {merged_path.name} 不是最新，请运行: "
                  f"python scripts/merge_configs.py", file=sys.stderr)
            return 1
        print(f"  [OK]   {merged_path.name} 已是最新（{result['count']} 个版本）")
        return 0

    print(f"  [OK]   全量配置已生成: {merged_path}")
    print(f"  [INFO] 版本数: {result['count']}  最新: {result['latest'] or '(空)'}")
    print(f"  [INFO] 合并来源: {len(result['hook_files'])} 个国内版文件"
          f" + known_configs.json")
    if result["added_to_known"]:
        print(f"  [INFO] known_configs.json 新增: {', '.join(result['added_to_known'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
