"""Local-only VIGI RTSP configuration. Never commit a populated config.json."""
import getpass
import json
import os
import sys
from urllib.parse import quote

def camera_url(cfg, environ=None):
    env = os.environ if environ is None else environ
    if cfg.get("camera_url"):
        return cfg["camera_url"]
    password = env.get("ECL_CAMERA_PASSWORD") or cfg.get("camera_password", "")
    if not password:
        return ""
    user = quote(cfg.get("camera_user", "admin"), safe="")
    password = quote(password, safe="")
    host = cfg["camera_ip"]
    port = int(cfg.get("camera_port", 554))
    stream = cfg.get("camera_stream", "stream1")
    if stream not in ("stream1", "stream2") or not 1 <= port <= 65535:
        raise ValueError("VIGI RTSP stream/port invalid")
    return f"rtsp://{user}:{password}@{host}:{port}/{stream}"

def configure_camera(cfg, path, force=False, simulate=False):
    """Ask once in an interactive local console; skip when unattended."""
    if force or (not simulate and not camera_url(cfg) and sys.stdin.isatty()):
        password = getpass.getpass("VIGI CCTV password (Enter to skip): ")
        if password:
            # Preserve local settings; do not write the generated URL to disk.
            cfg["camera_url"] = ""
            cfg["camera_password"] = password
            path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
            print("CCTV settings saved locally.", flush=True)
    cfg["camera_url"] = camera_url(cfg)
    return cfg
