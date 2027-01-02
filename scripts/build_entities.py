"""Build an isolated production app. Never include secrets or a Lab handler."""
import argparse
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "cognitive_agent/lab_web"
MODULES = """__init__ core store models lumen lumen_stream initiative reactions talk personal
registry private_store retention voice_memory study study_probes meeting loan social social_api
continuity recall studio rehearsal becoming entities playground hosted_auth hosted_store hosted_console hosted_keys hosted_mcp hosted_billing""".split()
ASSETS = "connect.mjs account.mjs beta.mjs beta.css entities.css entities.mjs lumen-audio.mjs".split()


def build(out):
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use an empty output directory")
    files = {"api/hosted.py": ROOT / "deploy/hosted.py"}
    for name in MODULES:
        files[f"cognitive_agent/{name}.py"] = ROOT / f"cognitive_agent/{name}.py"
    for name in ASSETS:
        files[f"public/entities/{name}"] = WEB / name
    for name in ("bot.mjs", "bot.css", "simulator.html"):
        files[f"public/entities/{name}"] = ROOT / "examples/lilbot" / name
    for name, source in files.items():
        if not source.is_file() or source.resolve() != source:
            raise ValueError(f"Unexpected source {source}")
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    html = (WEB / "beta.html").read_text()
    workspace = (WEB / "entities.html").read_text().split("<main>", 1)[1].split("</main>", 1)[0]
    workspace = workspace.replace('href="/lilbot"', 'href="/entities/simulator.html"')
    workspace = workspace.replace('id="local-guide"', 'id="local-guide" hidden')
    workspace = workspace.replace('id="local-run"', 'id="local-run" hidden')
    workspace = workspace.replace("Or import a profile from My entities", "Or import an exported profile")
    html = html.replace("<!-- workspace -->", '<main id="workspace" hidden>' + workspace + '</main>')
    (out / "public/console.html").write_text(html)
    simulator = out / "public/entities/simulator.html"
    simulator.write_text(simulator.read_text().replace('"/bot.', '"/entities/bot.'))
    (out / "requirements.txt").write_text("webauthn==2.8.0\nstripe==17.2.0\n")
    csp = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; "
           "connect-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; "
           "form-action 'self'; frame-ancestors 'none'")
    headers = {"Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff",
               "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
               "Cache-Control": "private, no-store"}
    config = {
        "framework": None, "outputDirectory": "public", "buildCommand": "echo Entities",
        "functions": {"api/hosted.py": {"includeFiles": "cognitive_agent/**", "maxDuration": 45}},
        "headers": [{"source": "/(.*)", "headers": [{"key": k, "value": v} for k, v in headers.items()]}],
        "rewrites": [{"source": path, "destination": "/console.html"} for path in ("/entities", "/entities/")]
        + [{"source": "/entities/" + path, "destination": "/api/hosted"}
           for path in ("status", "console", "v1/:path*", "mcp", "stripe/webhook")],
    }
    (out / "vercel.json").write_text(json.dumps(config, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    build(parser.parse_args().out)
