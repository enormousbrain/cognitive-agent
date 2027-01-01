"""Assemble a standalone Talk to Lumen preview in an empty output directory."""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cognitive_agent.talk import MODULES, PHYSICAL

PUBLIC = ("lumen.html", "lumen.js", "lumen.css", "lumen-audio.mjs", "initiative.mjs",
          "private.html", "private.css", "private.mjs", "private-client.mjs",
          "continuity.html", "continuity.css", "continuity.mjs", "continuity-store.mjs", "handoff-clock.mjs",
          "social.html", "social.css", "social.mjs", "social-memory.mjs", "relationships.mjs")
PYTHON = ("__init__", "core", "store", "models", "lumen", "lumen_stream", "initiative", "reactions", "talk",
          "personal", "private_api", "private_store",
          "study", "study_probes", "meeting", "loan", "social", "social_api", "continuity", "recall")


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise SystemExit("Use an empty output directory")
    files = {"api/lumen.py": ROOT / "deploy/lumen.py"}
    for name in PUBLIC:
        files[f"public/{name}"] = ROOT / "cognitive_agent/lab_web" / name
    for name in PYTHON:
        path = f"cognitive_agent/{name}.py"
        files[path] = ROOT / path
    for source in files.values():
        if not source.is_file() or source.resolve() != source:
            raise SystemExit(f"Missing or linked source file: {source}")
    for path, source in files.items():
        destination = output / path
        destination.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, destination)

    # The Organism runtime stays on its original host. No wildcard proxy.
    rewrites = [{"source": path, "destination": "/lumen.html"}
                for path in ("/", "/cognitive-agent", "/talk")]
    rewrites.extend({"source": "/" + page, "destination": "/" + page + ".html"}
                    for page in ("social", "continuity", "private"))
    assets = set(MODULES) | set(PHYSICAL) | {"chimera/LICENSE.txt", "chimera/CMUDICT-LICENSE.txt"}
    rewrites.extend({"source": f"/organism/{name}",
                     "destination": f"https://organism-eight.vercel.app/{name}"}
                    for name in sorted(assets))
    config = {
        "framework": None,
        "buildCommand": "echo Lumen",
        "outputDirectory": "public",
        "functions": {"api/lumen.py": {"includeFiles": "cognitive_agent/**"}},
        "rewrites": rewrites,
        "headers": [{"source": "/private(\\.html)?", "headers": [
            {"key": "X-Frame-Options", "value": "DENY"},
            {"key": "Referrer-Policy", "value": "no-referrer"},
            {"key": "Cache-Control", "value": "private, no-store"},
            {"key": "Content-Security-Policy", "value": (
                "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                "worker-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'")},
        ]}],
    }
    (output / "vercel.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
