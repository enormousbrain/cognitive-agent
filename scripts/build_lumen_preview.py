"""Assemble a standalone Talk to Lumen preview in an empty output directory."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cognitive_agent.talk import ASSETS
from cognitive_agent.private_store import project_settings

PUBLIC = ("lumen.html", "lumen.js", "lumen.css", "lumen-audio.mjs", "initiative.mjs",
          "studio.html", "studio.css", "studio.mjs", "stays.css", "stays.mjs",
          "becoming.css", "becoming.mjs", "becoming-audio.mjs",
          "rehearsal.css", "rehearsal.mjs", "rehearsal-worker.mjs", "rehearsal-render.mjs", "rehearsal-ear.mjs",
          "private.html", "private.css", "private.mjs", "private-client.mjs",
          "registry.css", "registry.mjs", "attunement.css", "attunement.mjs",
          "entities.html", "entities.css", "entities.mjs",
          "voice-development.mjs", "voice-tap.mjs", "voice-analysis.mjs", "voice-worklet.mjs",
          "continuity.html", "continuity.css", "continuity.mjs", "continuity-store.mjs", "handoff-clock.mjs",
          "social.html", "social.css", "social.mjs", "social-memory.mjs", "relationships.mjs")
PYTHON = ("__init__", "core", "store", "models", "lumen", "lumen_stream", "initiative", "reactions", "talk",
          "entities", "studio", "becoming", "rehearsal", "playground",
          "personal", "private_api", "private_store", "voice_memory", "registry", "retention", "stays",
          "study", "study_probes", "meeting", "loan", "social", "social_api", "continuity", "recall")


def page_headers(page, *, speech=False):
    # Only the voice renderer needs WebAssembly and a blob worker.
    wasm = " 'wasm-unsafe-eval'" if speech else ""
    worker = "worker-src 'self' blob:; " if speech else ""
    headers = [
        {"key": "X-Frame-Options", "value": "DENY"},
        {"key": "Referrer-Policy", "value": "no-referrer"},
        {"key": "Cache-Control", "value": "private, no-store"},
        {"key": "Content-Security-Policy", "value": (
            f"default-src 'self'; script-src 'self'{wasm}; "
            "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
            f"{worker}object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'")},
    ]
    if page == "studio":
        headers.append({"key": "Permissions-Policy", "value": "microphone=()"})
    return {"source": f"/{page}(\\.html)?", "headers": headers}


def build(output, bundle_supabase=False):
    project = project_settings(os.environ) if bundle_supabase else None
    if bundle_supabase and not project:
        raise SystemExit("Supply the Supabase project URL and a publishable key")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise SystemExit("Use an empty output directory")
    files = {"api/lumen.py": ROOT / "deploy/lumen.py"}
    for name in PUBLIC:
        files[f"public/{name}"] = ROOT / "cognitive_agent/lab_web" / name
    for name in ("simulator.html", "bot.css", "bot.mjs"):
        target = "lilbot.html" if name == "simulator.html" else name
        files[f"public/{target}"] = ROOT / "examples/lilbot" / name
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

    if project:
        (output / "cognitive_agent/lumen-project.json").write_text(json.dumps({
            "LUMEN_SUPABASE_URL": project[0], "LUMEN_SUPABASE_PUBLISHABLE_KEY": project[1]
        }) + "\n", encoding="utf-8")

    # The Organism runtime stays on its original host. No wildcard proxy.
    rewrites = [{"source": path, "destination": "/lumen.html"}
                for path in ("/", "/cognitive-agent", "/talk")]
    rewrites.extend({"source": "/" + page, "destination": "/" + page + ".html"}
                    for page in ("social", "continuity", "private", "studio", "entities", "lilbot"))
    assets = set(ASSETS) | {"chimera/LICENSE.txt", "chimera/CMUDICT-LICENSE.txt"}
    rewrites.extend({"source": f"/organism/{name}",
                     "destination": f"https://organism-eight.vercel.app/{name}"}
                    for name in sorted(assets))
    config = {
        "framework": None,
        "buildCommand": "echo Lumen",
        "outputDirectory": "public",
        "functions": {"api/lumen.py": {"includeFiles": "cognitive_agent/**"}},
        "rewrites": rewrites,
        "headers": [page_headers("lilbot"), page_headers("entities", speech=True), page_headers("private", speech=True), page_headers("studio", speech=True),
                    {"source": "/voice-analysis\\.mjs", "headers": [
                        {"key": "Content-Security-Policy", "value": (
                            "default-src 'none'; script-src 'self'; connect-src 'none'")},
                        {"key": "Cache-Control", "value": "private, no-store"},
                    ]},
                    {"source": "/rehearsal-worker\\.mjs", "headers": [
                        {"key": "Content-Security-Policy", "value": (
                            "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'")},
                        {"key": "Cache-Control", "value": "private, no-store"},
                    ]}],
    }
    (output / "vercel.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-supabase", action="store_true",
                        help="Pin this preview to the public LUMEN_SUPABASE_* settings")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.output, args.bundle_supabase)
