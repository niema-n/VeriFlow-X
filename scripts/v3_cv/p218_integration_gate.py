"""P2.18 conditional integration gate. Pure decision logic: it changes nothing in the backend or the frontend.

Modes returned:
  opencv_manual_confirmation : default and every NO-GO. OpenCV proposes a quadrilateral, the user confirms or
                               corrects it, or captures manually. No model output reaches the user as a decision.
  candidate_shadow           : the frozen candidate runs next to OpenCV, its output is logged and compared, never shown
                               as a decision. Needs GO_AVEC_RESERVES (or better) AND a written authorisation.
  candidate_primary          : only after GO_OPERATIONAL... AND a passed real-invoice pilot AND a written authorisation.
"""

import json
import sys
from pathlib import Path

META = Path(__file__).resolve().parents[2] / "data" / "p212_public_proxy_v2"
FALLBACK = {"mode": "opencv_manual_confirmation", "ui_contract": ["OpenCV proposes the quadrilateral", "the user confirms or drags the corners", "or captures manually",
                                                                  "no automatic acceptance of a model result"]}


def gate(meta=META):
    qual, fz, auth = meta / "p217-qualification.json", meta / "p217-freeze.json", meta / "p218-authorisation.json"
    why = []
    if not qual.exists() or not fz.exists():
        return {**FALLBACK, "reason": "no P2.17 qualification yet"}
    q, f = json.loads(qual.read_text(encoding="utf-8")), json.loads(fz.read_text(encoding="utf-8"))
    if q.get("smoke") or q["decision"]["decision"] == "SMOKE":
        return {**FALLBACK, "reason": "only a smoke run exists"}
    decision = q["decision"]["decision"]
    if decision == "NO-GO":
        return {**FALLBACK, "reason": "P2.17 NO-GO"}
    if not auth.exists():
        return {**FALLBACK, "reason": f"P2.17 {decision} but no written authorisation (p218-authorisation.json)"}
    a = json.loads(auth.read_text(encoding="utf-8"))
    if a.get("candidate_onnx_sha256") != f["candidate_onnx_sha256"] or a.get("authorised_by") in (None, "", "ai", "bot"):
        return {**FALLBACK, "reason": "authorisation does not name the frozen candidate hash or a human authoriser"}
    mode = a.get("mode")
    if mode == "candidate_primary":
        if not decision.startswith("GO_OPERATIONAL") or not a.get("real_invoice_pilot_passed"):
            return {**FALLBACK, "reason": "primary mode needs GO_OPERATIONAL and a passed real-invoice pilot"}
        return {"mode": "candidate_primary", "candidate_onnx_sha256": f["candidate_onnx_sha256"], "reason": "authorised"}
    if mode == "candidate_shadow":
        return {"mode": "candidate_shadow", "candidate_onnx_sha256": f["candidate_onnx_sha256"], "visible_to_user": False,
                "fallback": FALLBACK, "reason": f"{decision} with written authorisation"}
    return {**FALLBACK, "reason": f"unknown mode {mode}"}


if __name__ == "__main__":
    print(json.dumps(gate(), indent=1))
    sys.exit(0)
