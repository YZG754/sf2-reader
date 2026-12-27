"""预设列表导出：TXT / CSV / JSON；批量文件夹导出 + 汇总表。"""
from __future__ import annotations

import csv
import io
import json
import os

from .i18n import tr
from .parser import SoundFont

FIELDS = ["bank", "patch", "name", "key_lo", "key_hi", "instruments"]


def preset_rows(sf: SoundFont) -> list:
    rows = []
    for p in sf.sorted_presets():
        lo, hi = sf.preset_key_range(p)
        rows.append({
            "bank": p.bank,
            "patch": p.patch,
            "name": p.name,
            "key_lo": lo,
            "key_hi": hi,
            "key_range": f"{lo}-{hi}",
            "instruments": sf.preset_instrument_names(p),
        })
    return rows


def export_text(sf: SoundFont, fmt: str) -> str:
    fmt = fmt.lower().lstrip(".")
    rows = preset_rows(sf)
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2)
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["bank", "patch", "name", "key_lo", "key_hi", "instruments"])
        for r in rows:
            writer.writerow([r["bank"], r["patch"], r["name"], r["key_lo"],
                             r["key_hi"], "; ".join(r["instruments"])])
        return buf.getvalue()
    if fmt == "txt":
        lines = [tr("export_header", name=os.path.basename(sf.path), n=len(rows)),
                 tr("export_columns")]
        for r in rows:
            lines.append("\t".join([
                str(r["bank"]), str(r["patch"]), r["name"], r["key_range"],
                "; ".join(r["instruments"])]))
        return "\n".join(lines) + "\n"
    raise ValueError(tr("export_bad_format", fmt=fmt))


def export_file(sf: SoundFont, out_path: str) -> str:
    fmt = os.path.splitext(out_path)[1].lower().lstrip(".") or "txt"
    text = export_text(sf, fmt)
    encoding = "utf-8-sig" if fmt == "csv" else "utf-8"  # CSV 带 BOM 方便 Excel
    with open(out_path, "w", encoding=encoding, newline="") as fh:
        fh.write(text)
    return out_path


def batch_export(input_dir: str, output_dir: str, fmt: str = "csv",
                 recursive: bool = True, progress=None, cancel=None) -> dict:
    """扫描文件夹（含子文件夹）里所有 .sf2，每个出一份导出文件，
    另出一份汇总表。读不出的文件在汇总里写明原因，不中断整批。
    返回 {"ok": [...], "failed": [...], "summary": 路径}。"""
    fmt = fmt.lower().lstrip(".")
    os.makedirs(output_dir, exist_ok=True)
    found = []
    if recursive:
        for root, _dirs, files in os.walk(input_dir):
            for name in files:
                if name.lower().endswith(".sf2"):
                    found.append(os.path.join(root, name))
    else:
        for name in os.listdir(input_dir):
            if name.lower().endswith(".sf2"):
                found.append(os.path.join(input_dir, name))
    found.sort()

    ok, failed = [], []
    summary_rows = []
    used_names = set()
    cancelled = False
    for index, path in enumerate(found):
        if cancel is not None and cancel():
            cancelled = True
            break
        if progress is not None:
            progress(index, len(found), os.path.basename(path))
        rel = os.path.relpath(path, input_dir)
        try:
            sf = SoundFont(path)
            try:
                if not sf.presets and sf.warnings:
                    raise ValueError("；".join(sf.warnings[:3]))
                base = os.path.splitext(rel)[0].replace(os.sep, "_")
                out_name = f"{base}.{fmt}"
                n = 2
                while out_name in used_names:
                    out_name = f"{base}_{n}.{fmt}"
                    n += 1
                used_names.add(out_name)
                out_path = os.path.join(output_dir, out_name)
                export_file(sf, out_path)
                ok.append(path)
                summary_rows.append({
                    "file": rel, "status": tr("batch_ok"), "presets": len(sf.presets),
                    "instruments": len(sf.instruments), "samples": len(sf.samples),
                    "output": out_name,
                    "warnings": "；".join(sf.warnings),
                })
            finally:
                sf.close()
        except Exception as exc:  # 读不出不中断整批
            failed.append(path)
            summary_rows.append({
                "file": rel, "status": tr("batch_failed"), "presets": "", "instruments": "",
                "samples": "", "output": "", "warnings": f"{type(exc).__name__}: {exc}",
            })

    summary_path = os.path.join(output_dir, f"{tr('summary_filename')}.{fmt if fmt in ('csv', 'json') else 'txt'}")
    if summary_path.endswith(".json"):
        with open(summary_path, "w", encoding="utf-8") as fh:
            json.dump(summary_rows, fh, ensure_ascii=False, indent=2)
    elif summary_path.endswith(".csv"):
        with open(summary_path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(
                fh, fieldnames=["file", "status", "presets", "instruments",
                                "samples", "output", "warnings"])
            writer.writeheader()
            writer.writerows(summary_rows)
    else:
        with open(summary_path, "w", encoding="utf-8") as fh:
            fh.write(tr("summary_columns") + "\n")
            for r in summary_rows:
                fh.write("\t".join(str(r[k]) for k in
                                     ("file", "status", "presets", "instruments",
                                      "samples", "output", "warnings")) + "\n")
    if progress is not None:
        progress(len(ok) + len(failed), len(found), "")
    return {"ok": ok, "failed": failed, "summary": summary_path,
            "cancelled": cancelled}
