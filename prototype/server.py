import json
import os
import re
import cgi
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def load_env():
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

load_env()

class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/kokoro/status":
            try:
                import kokoro  # noqa: F401
                import soundfile  # noqa: F401
                return self.send_json(200, {"ready": True})
            except Exception as error:
                return self.send_json(200, {"ready": False, "message": "Kokoro packages are not installed yet"})
        if parsed.path == "/api/render/status":
            ffmpeg = shutil.which("ffmpeg")
            ffprobe = shutil.which("ffprobe")
            return self.send_json(200, {"ready": bool(ffmpeg and ffprobe), "ffmpeg": ffmpeg, "ffprobe": ffprobe})
        if parsed.path == "/api/local-config":
            client_ip = self.client_address[0]
            if client_ip not in ("127.0.0.1", "::1"):
                return self.send_json(403, {"error": "Local access only"})
            return self.send_json(200, {"pexelsKey": os.environ.get("PEXELS_API_KEY", "").strip()})
        if parsed.path != "/api/pexels/videos":
            return super().do_GET()
        api_key = os.environ.get("PEXELS_API_KEY", "").strip()
        if not api_key:
            return self.send_json(503, {"error": "Pexels is not configured yet"})
        query = urllib.parse.parse_qs(parsed.query).get("query", [""])[0].strip()
        if not query:
            return self.send_json(400, {"error": "Search query is required"})
        params = urllib.parse.urlencode({"query": query, "orientation": "portrait", "size": "medium", "per_page": 9})
        request = urllib.request.Request(
            f"https://api.pexels.com/v1/videos/search?{params}",
            headers={"Authorization": api_key, "User-Agent": "FYT-Studio/0.1"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                source = json.load(response)
            videos = []
            for item in source.get("videos", []):
                files = [f for f in item.get("video_files", []) if f.get("file_type") == "video/mp4"]
                if not files:
                    continue
                files.sort(key=lambda f: (abs((f.get("height") or 0) - 1920), -(f.get("height") or 0)))
                selected = files[0]
                user = item.get("user") or {}
                videos.append({
                    "id": item.get("id"), "duration": item.get("duration"), "image": item.get("image"),
                    "width": selected.get("width"), "height": selected.get("height"), "file": selected.get("link"),
                    "user": user.get("name", "Pexels creator"), "creator_url": user.get("url"), "pexels_url": item.get("url"),
                })
            return self.send_json(200, {"videos": videos})
        except urllib.error.HTTPError as error:
            message = "Pexels rejected the request"
            if error.code == 401:
                message = "The Pexels API key is invalid"
            elif error.code == 429:
                message = "Pexels rate limit reached"
            return self.send_json(error.code, {"error": message})
        except Exception as error:
            detail = str(error) or repr(error)
            return self.send_json(502, {"error": f"Unable to reach Pexels: {detail}"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/render":
            return self.render_video()
        if parsed.path != "/api/kokoro/generate":
            return self.send_json(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            text = str(payload.get("text", "")).strip()
            voice = str(payload.get("voice", "af_heart")).strip()
            speed = float(payload.get("speed", 1.0))
            if not text:
                return self.send_json(400, {"error": "Narration text is required"})
            if len(text) > 6000:
                return self.send_json(400, {"error": "Narration is too long for one request"})
            if not re.fullmatch(r"[a-z]{2}_[a-z0-9_]+", voice):
                return self.send_json(400, {"error": "Invalid voice"})
            from kokoro import KPipeline
            import numpy as np
            import soundfile as sf
            pipeline = KPipeline(lang_code="a")
            parts = [audio for _, _, audio in pipeline(text, voice=voice, speed=max(.7, min(1.3, speed)))]
            if not parts:
                return self.send_json(500, {"error": "Kokoro produced no audio"})
            output_dir = ROOT / "generated_audio"
            output_dir.mkdir(exist_ok=True)
            filename = f"narration-{int(time.time() * 1000)}.wav"
            sf.write(output_dir / filename, np.concatenate(parts), 24000)
            return self.send_json(200, {"url": f"/generated_audio/{filename}", "voice": voice})
        except ModuleNotFoundError:
            return self.send_json(503, {"error": "Kokoro is not installed. Run setup-kokoro.ps1 first."})
        except Exception as error:
            return self.send_json(500, {"error": str(error) or repr(error)})

    def render_video(self):
        try:
            content_type = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in content_type:
                return self.send_json(400, {"error": "Multipart render request required"})
            form = cgi.FieldStorage(
                fp=self.rfile,
                headers=self.headers,
                environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": content_type},
            )
            project = json.loads(form.getfirst("project", "{}"))
            upload_dir = Path(tempfile.mkdtemp(prefix="fyt-upload-", dir=ROOT))
            uploaded = {}
            try:
                for key in form.keys():
                    if key == "project":
                        continue
                    item = form[key]
                    if isinstance(item, list):
                        item = item[0]
                    if not getattr(item, "file", None):
                        continue
                    suffix = Path(getattr(item, "filename", "") or "asset.bin").suffix
                    destination = upload_dir / f"{re.sub(r'[^a-zA-Z0-9_-]', '_', key)}{suffix}"
                    with destination.open("wb") as target:
                        shutil.copyfileobj(item.file, target)
                    uploaded[key] = destination
                from render_engine import render_project
                output = render_project(project, uploaded, ROOT)
            finally:
                shutil.rmtree(upload_dir, ignore_errors=True)
            return self.send_json(200, {"url": f"/renders/{output.name}", "filename": output.name})
        except Exception as error:
            return self.send_json(500, {"error": str(error) or repr(error)})

if __name__ == "__main__":
    os.chdir(ROOT)
    print("FYT Studio running at http://localhost:4173")
    ThreadingHTTPServer(("127.0.0.1", 4173), Handler).serve_forever()
