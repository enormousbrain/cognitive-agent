"""Boundary for local synthetic studies. No access to the configured model registry."""
from .meeting import DETAIL, opening
from .store import Conflict
from .study import TOPICS, fields, require, run, week


def compare(scenario, checkpoint=None):
    result, snapshot = run(scenario, checkpoint)
    if "meeting" in snapshot["state"]["study"]:
        # A counterfactual may be awaiting a different item. Never replay an
        # observed outcome against a check the entity did not perform.
        for frame in result["frames"]:
            frame["control"] = frame["meeting"]["low_curiosity"] if frame["meeting"] else None
        return {"scenario": scenario, **result}, snapshot
    # The matched control has no private interests to disclose. Keep its calendar
    # aligned by turning each operator disclosure into a withdrawal.
    control = {**scenario, "reflection": False, "events": [
        {"kind": "share", "topic": None} if e["kind"] == "share" else e
        for e in scenario["events"]]}
    baseline, _ = run(control)
    for frame, other in zip(result["frames"], baseline["frames"], strict=True):
        frame["control"] = other["selected"]
    return {"scenario": scenario, **result}, snapshot


def slots(store):
    result = {}
    for key in ("a", "b"):
        version, saved = store.load(key)
        result[key] = {"version": version, "time": saved["state"]["time"] if saved else None}
    return result


def catalog(store):
    return {"meeting": opening(), "example": opening(True), "detail": DETAIL,
            "topics": TOPICS, "weeks": {k: week(k) for k in TOPICS}, "slots": slots(store)}


def handle(request, store):
    """Save only server-computed snapshots. Client supplies an input journal or a slot."""
    require(isinstance(request, dict))
    op = request.get("op")
    if op == "run":
        fields(request, "op", "scenario", "base")
        checkpoint = None
        if request["base"] is not None:
            ref = request["base"]
            fields(ref, "slot", "version")
            version, checkpoint = store.load(ref["slot"])
            if not checkpoint or type(ref["version"]) is not int or version != ref["version"]:
                raise Conflict("Checkpoint changed. Restore it again or start a branch.")
        result, _ = compare(request["scenario"], checkpoint)
        return result
    if op == "save":
        fields(request, "op", "slot", "version", "scenario")
        _, snapshot = run(request["scenario"])
        version = store.save(request["slot"], snapshot, request["version"])
        return {"version": version, "time": snapshot["state"]["time"]}
    if op == "load":
        fields(request, "op", "slot")
        version, checkpoint = store.load(request["slot"])
        require(checkpoint is not None, "Checkpoint is empty")
        result, _ = compare(checkpoint["scenario"], checkpoint)
        return {"version": version, "run": result}
    if op == "delete":
        fields(request, "op", "slot", "version")
        return {"version": store.delete(request["slot"], request["version"]), "time": None}
    raise ValueError("Unknown study operation")
