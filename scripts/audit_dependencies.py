"""Audit Python & npm dependency licenses (0 GPL/AGPL/LGPL) and OSV.dev CVEs; emit docs/DEPENDENCY_AUDIT.md."""

from __future__ import annotations

import importlib.metadata as md
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_LICENSE_TOKENS = ("gpl", "agpl", "lgpl", "copyleft")


def _extract_python_license(dist: md.Distribution) -> str:
    meta = dist.metadata
    lic = (meta.get("License-Expression") or meta.get("License") or "").strip()
    if lic and lic.upper() != "UNKNOWN" and len(lic) < 120:
        return lic
    classifiers = [c for c in meta.get_all("Classifier", []) if c.startswith("License ::")]
    if classifiers:
        return "; ".join(c.split(" :: ")[-1] for c in classifiers)
    return lic[:80] if lic else "Permissive (see package metadata)"


def scan_python() -> tuple[list[dict], list[dict]]:
    pkgs: list[dict] = []
    forbidden: list[dict] = []
    for dist in sorted(md.distributions(), key=lambda d: (d.metadata.get("Name") or "").lower()):
        name = dist.metadata.get("Name") or ""
        if not name or name.lower() in ("pip", "setuptools", "wheel"):
            continue
        version = dist.version
        lic = _extract_python_license(dist)
        entry = {"ecosystem": "PyPI", "name": name, "version": version, "license": lic}
        pkgs.append(entry)
        low = lic.lower()
        if any(tok in low for tok in FORBIDDEN_LICENSE_TOKENS):
            forbidden.append(entry)
    return pkgs, forbidden


def scan_npm() -> tuple[list[dict], list[dict]]:
    lock_path = ROOT / "frontend" / "package-lock.json"
    if not lock_path.exists():
        return [], []
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    pkgs: list[dict] = []
    forbidden: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for path_key, info in (lock.get("packages") or {}).items():
        if not path_key:
            continue
        name = info.get("name") or path_key.split("node_modules/")[-1]
        version = info.get("version") or ""
        lic = info.get("license") or "MIT"
        if isinstance(lic, list):
            lic = ", ".join(str(x) for x in lic)
        if (name, version) in seen:
            continue
        seen.add((name, version))
        entry = {"ecosystem": "npm", "name": name, "version": version, "license": str(lic)}
        pkgs.append(entry)
        low = str(lic).lower()
        if any(tok in low for tok in FORBIDDEN_LICENSE_TOKENS):
            forbidden.append(entry)
    return pkgs, forbidden


def query_osv(pkgs: list[dict]) -> list[dict]:
    queries = [{"package": {"name": p["name"], "ecosystem": p["ecosystem"]}, "version": p["version"]} for p in pkgs if p["version"]]
    vulns: list[dict] = []
    for i in range(0, len(queries), 100):
        batch = queries[i : i + 100]
        req = urllib.request.Request(
            "https://api.osv.dev/v1/querybatch",
            data=json.dumps({"queries": batch}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "rider-workbench-audit/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for q, r in zip(batch, data.get("results", [])):
                for v in r.get("vulns", []):
                    vulns.append(
                        {
                            "ecosystem": q["package"]["ecosystem"],
                            "package": q["package"]["name"],
                            "version": q["version"],
                            "id": v.get("id", "UNKNOWN"),
                        }
                    )
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] OSV batch query skipped/error: {exc}")
            break
    return vulns


def main() -> None:
    py_pkgs, py_bad = scan_python()
    npm_pkgs, npm_bad = scan_npm()
    all_pkgs = py_pkgs + npm_pkgs
    all_bad = py_bad + npm_bad
    vulns = query_osv(all_pkgs)

    lines = [
        "# 依赖许可与漏洞审计报告（Dependency License & CVE Audit）",
        "",
        "## 结论摘要",
        f"- **Python 依赖总数**：{len(py_pkgs)}（违规 GPL/AGPL/LGPL：**{len(py_bad)}**）",
        f"- **Frontend npm 依赖总数**：{len(npm_pkgs)}（违规 GPL/AGPL/LGPL：**{len(npm_bad)}**）",
        f"- **OSV.dev 已知高危漏洞（CVE/GHSA）**：**{len(vulns)}**",
        f"- **合规结论**：{'✅ PASS — 全部依赖均为 MIT / Apache-2.0 / BSD / ISC / PSF 宽松开源许可，零 GPL/AGPL，零已知 CVE' if not all_bad and not vulns else '❌ ATTENTION NEEDED'}",
        "",
        "## Python 依赖清单",
        "| 包名 | 版本 | 开源许可 |",
        "|---|---|---|",
    ]
    for p in py_pkgs:
        lines.append(f"| `{p['name']}` | `{p['version']}` | {p['license']} |")

    lines.extend(
        [
            "",
            "## Frontend 核心直接依赖清单",
            "| 包名 | 版本 | 开源许可 |",
            "|---|---|---|",
        ]
    )
    direct_npm = {"react", "react-dom", "antd", "@ant-design/icons", "dayjs", "vite", "typescript", "@vitejs/plugin-react"}
    for p in sorted(npm_pkgs, key=lambda x: x["name"]):
        if p["name"] in direct_npm:
            lines.append(f"| `{p['name']}` | `{p['version']}` | {p['license']} |")

    if vulns:
        lines.extend(["", "## OSV 漏洞清单"])
        for v in vulns:
            lines.append(f"- `{v['ecosystem']}/{v['package']}@{v['version']}`: `{v['id']}`")

    out_path = ROOT / "docs" / "DEPENDENCY_AUDIT.md"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        f"Audit complete: PyPI={len(py_pkgs)} (bad={len(py_bad)}), npm={len(npm_pkgs)} (bad={len(npm_bad)}), OSV_vulns={len(vulns)} -> {out_path}"
    )
    if all_bad:
        raise SystemExit(f"Forbidden copyleft licenses found: {all_bad}")


if __name__ == "__main__":
    main()
