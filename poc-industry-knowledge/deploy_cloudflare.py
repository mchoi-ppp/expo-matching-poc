"""Deploy the private backend and add /industry without replacing catalog assets."""

import json
import os
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from build_cloudflare import ROOT, build


SETTING_NAMES = ("CLOUDFLARE_ACCOUNT_ID", "GATEWAY_WORKER_NAME", "GATEWAY_HOST",
                 "ACCESS_TEAM_DOMAIN", "ACCESS_AUD")


# Bindings gateway.mjs reads; the deploy sets all of them explicitly on every upload.
ACCESS_BINDINGS = ("ALLOWED_HOST", "ACCESS_TEAM_DOMAIN", "ACCESS_AUD")


def load_settings(env_file=ROOT / ".env", environ=os.environ):
    """Read deployment targets from .env (git-ignored); real environment variables win."""
    values = {}
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    values.update({name: environ[name] for name in SETTING_NAMES if environ.get(name)})
    missing = [name for name in SETTING_NAMES if not values.get(name)]
    if missing:
        raise SystemExit(f"배포 설정이 없습니다: {', '.join(missing)}. "
                         ".env.example을 .env로 복사해 값을 채우거나 환경 변수로 지정하세요.")
    return {name: values[name] for name in SETTING_NAMES}


def api(token, account, path, *, method="GET", data=None, content_type="application/json"):
    request = Request(f"https://api.cloudflare.com/client/v4/accounts/{account}/{path}",
                      method=method, data=data,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": content_type})
    try:
        with urlopen(request, timeout=60) as response:
            result = json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Cloudflare HTTP {error.code}: {error.read().decode()}") from error
    if not result.get("success"):
        raise RuntimeError(str(result.get("errors")))
    return result["result"]


def deploy():
    settings = load_settings()
    account = settings["CLOUDFLARE_ACCOUNT_ID"]
    gateway = settings["GATEWAY_WORKER_NAME"]
    host = settings["GATEWAY_HOST"]
    config = build(ROOT / ".wrangler/cloud")
    subprocess.run(["npx", "--yes", "wrangler", "deploy", "--config", str(config)], check=True)
    result = subprocess.run(["npx", "--yes", "wrangler", "auth", "token", "--json"],
                            capture_output=True, text=True, check=True)
    token = json.loads(result.stdout)["token"]
    route = f"workers/scripts/{gateway}"
    current = api(token, account, route + "/settings")
    backup = config.parent / "gateway-settings-before.json"
    backup.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n")
    asset_config = current.get("assets", {}).get("config", {})
    metadata = {
        "main_module": "gateway.mjs", "keep_assets": True,
        "compatibility_date": current.get("compatibility_date", "2026-12-06"),
        "compatibility_flags": current.get("compatibility_flags", []),
        "keep_bindings": ["plain_text", "secret_text"],
        "bindings": [
            *[binding for binding in current.get("bindings", [])
              if binding["name"] not in {"ASSETS", "INDUSTRY", *ACCESS_BINDINGS}
              and binding["type"] not in {"plain_text", "secret_text"}],
            {"name": "ASSETS", "type": "assets"},
            {"name": "INDUSTRY", "type": "service", "service": "poc-industry-knowledge"},
            {"name": "ALLOWED_HOST", "type": "plain_text", "text": host},
            {"name": "ACCESS_TEAM_DOMAIN", "type": "plain_text",
             "text": settings["ACCESS_TEAM_DOMAIN"]},
            {"name": "ACCESS_AUD", "type": "plain_text", "text": settings["ACCESS_AUD"]},
        ],
        "assets": {"config": {**asset_config, "run_worker_first": ["/industry", "/industry/*"]}},
    }
    boundary = "industry-" + uuid4().hex
    parts = []
    for name, filename, content_type, content in [
        ("metadata", "metadata.json", "application/json", json.dumps(metadata).encode()),
        ("gateway.mjs", "gateway.mjs", "application/javascript+module", (ROOT / "gateway.mjs").read_bytes()),
    ]:
        parts.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
                      f"filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n").encode()
                     + content + b"\r\n")
    payload = b"".join(parts) + f"--{boundary}--\r\n".encode()
    uploaded = api(token, account, route, method="PUT", data=payload,
                   content_type=f"multipart/form-data; boundary={boundary}")
    print("Gateway deployed:", uploaded.get("id", gateway))
    print("Catalog assets preserved; settings backup:", backup)
    print(f"Industry URL: https://{host}/industry/")


if __name__ == "__main__":
    deploy()
