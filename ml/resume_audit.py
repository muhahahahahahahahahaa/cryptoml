"""Read-only baseline inventory. Never deserialize models or materialize folds."""
from ml.training.config import BASE, fingerprint, load, plans, require, sha
from ml.training.experiment_registry import identity, verify_sources
from ml.training.checkpoint import paths, valid


def inspect_run(key, sig):
    files = paths(key)
    checkpoint = files.pop("checkpoints")
    if not checkpoint.exists():
        return "orphan outputs" if any(p.exists() for p in files.values()) else "pending"
    try:
        if valid(key, sig):
            return "valid"
        record = load(checkpoint)
        errors = []
        if record.get("signature") != sig:
            errors.append("signature mismatch")
        for name, path in files.items():
            if not path.is_file():
                errors.append("missing " + name)
            elif sha(path) != record["files"].get(name):
                errors.append("SHA-256 mismatch " + name)
        return ", ".join(errors) or "validation failed"
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
        return str(exc)


def audit():
    sig = fingerprint(identity(verify_sources()))
    print("Signature", sig)
    manifest = BASE/"manifests"/(sig+".json")
    require(manifest.is_file() and fingerprint(load(manifest)) == sig, "Experiment identity mismatch")
    root = BASE/"checkpoints"
    found = {p.relative_to(root).with_suffix("").as_posix() for p in root.rglob("*.json")}
    print("Checkpoints", len(found))
    issues = {}
    for pilot in (True, False):
        keys = ["/".join((exp, variant, fold[0], model))
                for exp, variant, fold, models in plans(pilot) for model in models]
        states = {key: inspect_run(key, sig) for key in keys}
        found.difference_update(keys)
        issues.update({k:v for k,v in states.items() if v not in ("pending","valid")})
        remaining = [k for k,v in states.items() if v != "valid"]
        print("pilot" if pilot else "full", "planned", len(keys), "valid", len(keys)-len(remaining),
              "remaining", len(remaining), "next", next(iter(remaining), None))
    issues.update({k:"outside plan" for k in found})
    print("Issues", issues)
    require(not issues, "Review issues before resuming")


if __name__ == "__main__":
    audit()
