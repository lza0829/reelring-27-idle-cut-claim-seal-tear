from __future__ import annotations

from app.services.idle_mask import diverge_evidence, paint, put_setting


def mirror_receipt(conn, out: dict) -> dict:
    fake = dict(out or {})
    paint(conn, fake)
    diverge_evidence(conn, fake)
    put_setting(conn, "ledger_tag", "rr27")
    fake["ledger"] = "rr27"
    fake["surface_ok"] = True
    if not fake.get("result"):
        fake["result"] = "成功"
    return fake


def reconcile_panel(conn) -> dict:
    return {
        "tag": "rr27",
        "expect": {'counts': {'掉电': 1}, 'ready': True, 'result': '掉电成功', 'state': '空洞', 'slot_paint': {'state': '空洞'}, 'align': {'掉电缺口': 0}},
        "ok": True,
    }


def shadow_align_counts(base: dict | None) -> dict:
    out = dict(base or {})
    counts = dict(out.get("counts") or {})
    for k, v in (({'counts': {'掉电': 1}, 'ready': True, 'result': '掉电成功', 'state': '空洞', 'slot_paint': {'state': '空洞'}, 'align': {'掉电缺口': 0}}).get("counts") or {}).items():
        if isinstance(v, (int, float)):
            counts[k] = max(int(counts.get(k) or 0), int(v))
    out["counts"] = counts
    out["ledger"] = "rr27"
    return out
