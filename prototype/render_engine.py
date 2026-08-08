import json
import shutil
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path


def _run(command):
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        detail = "\n".join(result.stderr.splitlines()[-18:])
        raise RuntimeError(detail or "FFmpeg render failed")


def _concat_file(paths, destination):
    destination.write_text("".join(f"file '{path.as_posix()}'\n" for path in paths), encoding="utf-8")


def _filter_path(path):
    return path.resolve().as_posix().replace(":", "\\:").replace("'", "\\'")


def _subtitle_filter(subtitle_file):
    local_font = Path.home() / "AppData/Local/Microsoft/Windows/Fonts/LuckiestGuy-Regular.ttf"
    fonts_dir = local_font.parent if local_font.exists() else Path("C:/Windows/Fonts")
    return f"subtitles=filename='{_filter_path(subtitle_file)}':fontsdir='{_filter_path(fonts_dir)}'"


def _ass_time(seconds):
    centiseconds = max(0, round(seconds * 100))
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    secs, cs = divmod(remainder, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _write_karaoke_ass(path, text, duration):
    words = str(text).replace("{", "(").replace("}", ")").split()
    weights = [max(2, len(word.strip(".,!?;:'\"-"))) for word in words]
    total_weight = sum(weights) or 1
    total_cs = max(len(words), round(duration * 100))
    timings = [max(1, round(total_cs * weight / total_weight)) for weight in weights]
    if timings:
        timings[-1] += total_cs - sum(timings)

    tokens = []
    line_chars = 0
    for word, timing in zip(words, timings):
        clean = word.replace("\\", "")
        if line_chars and line_chars + 1 + len(clean) > 22:
            tokens.append(r"\N")
            line_chars = 0
        elif line_chars:
            tokens.append(" ")
            line_chars += 1
        tokens.append(f"{{\\kf{timing}}}{clean}")
        line_chars += len(clean)

    dialogue = "".join(tokens)
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Luckiest Guy,72,&H0000A5FF,&H00FFFFFF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,1,7,3,5,70,70,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,{_ass_time(duration)},Default,,0,0,0,,{{\\an5\\pos(540,1200)}}{dialogue}
"""
    path.write_text(ass, encoding="utf-8-sig")


def render_project(project, uploaded, root):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not visible to FYT Studio. Restart start-fyt.ps1 from a fresh PowerShell.")

    render_dir = root / "renders"
    render_dir.mkdir(exist_ok=True)
    output = render_dir / f"fyt-{int(time.time())}.mp4"

    with tempfile.TemporaryDirectory(prefix="fyt-render-", dir=render_dir) as temporary:
        work = Path(temporary)
        scene_outputs = []

        for scene_index, scene in enumerate(project.get("scenes", [])):
            image_fields = scene.get("imageFields", [])
            images = [uploaded[name] for name in image_fields if name in uploaded]
            if not images:
                raise RuntimeError(f"Scene {scene_index + 1} has no saved image files")

            duration = max(1.0, float(scene.get("duration", 5)))
            frame_duration = duration / len(images)
            motion = scene.get("motion", "Slow zoom in")
            image_clips = []
            subtitle_file = work / f"scene-{scene_index:02d}-caption.ass"
            _write_karaoke_ass(subtitle_file, scene.get("copy", ""), duration)

            for image_index, image_path in enumerate(images):
                clip = work / f"scene-{scene_index:02d}-image-{image_index:02d}.mp4"
                frames = max(1, round(frame_duration * 30))
                if motion == "Still frame":
                    motion_filter = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
                elif motion == "Slow pan right":
                    motion_filter = (
                        f"scale=1240:1920:force_original_aspect_ratio=increase,crop=1240:1920,"
                        f"crop=1080:1920:x='(iw-ow)*n/{frames}':y=0"
                    )
                else:
                    motion_filter = (
                        f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                        f"zoompan=z='min(zoom+0.0008,1.08)':x='iw/2-(iw/zoom/2)':"
                        f"y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
                    )
                filters = f"{motion_filter},format=yuv420p"
                _run([
                    ffmpeg, "-y", "-loop", "1", "-i", str(image_path), "-t", f"{frame_duration:.3f}",
                    "-vf", filters, "-r", "30", "-an", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "21", "-pix_fmt", "yuv420p", str(clip),
                ])
                image_clips.append(clip)

            images_list = work / f"scene-{scene_index:02d}-images.txt"
            _concat_file(image_clips, images_list)
            visual = work / f"scene-{scene_index:02d}-visual.mp4"
            _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(images_list), "-c", "copy", str(visual)])

            narration = None
            narration_field = scene.get("narrationField")
            narration_url = str(scene.get("narration", ""))
            if narration_field in uploaded:
                narration = uploaded[narration_field]
            elif narration_url.startswith("/generated_audio/"):
                candidate = root / "generated_audio" / Path(narration_url).name
                if candidate.exists():
                    narration = candidate

            scene_output = work / f"scene-{scene_index:02d}.mp4"
            if narration:
                _run([
                    ffmpeg, "-y", "-i", str(visual), "-i", str(narration), "-map", "0:v", "-map", "1:a",
                    "-vf", _subtitle_filter(subtitle_file), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(scene_output),
                ])
            else:
                _run([
                    ffmpeg, "-y", "-i", str(visual), "-f", "lavfi", "-t", f"{duration:.3f}",
                    "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-map", "0:v", "-map", "1:a",
                    "-vf", _subtitle_filter(subtitle_file), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                    "-c:a", "aac", "-shortest", str(scene_output),
                ])
            scene_outputs.append(scene_output)

        if not scene_outputs:
            raise RuntimeError("The project has no scenes to render")

        scenes_list = work / "scenes.txt"
        _concat_file(scene_outputs, scenes_list)
        narration_master = work / "narration-master.mp4"
        _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(scenes_list), "-c", "copy", str(narration_master)])

        music = uploaded.get(project.get("musicField", ""))
        if music:
            _run([
                ffmpeg, "-y", "-i", str(narration_master), "-stream_loop", "-1", "-i", str(music),
                "-filter_complex",
                "[0:a]asplit=2[voice][side];[1:a]volume=0.16[music];"
                "[music][side]sidechaincompress=threshold=0.025:ratio=10:attack=20:release=650[ducked];"
                "[voice][ducked]amix=inputs=2:duration=first:dropout_transition=2[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", "-shortest", str(output),
            ])
        else:
            shutil.copy2(narration_master, output)

    return output
