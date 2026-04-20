"""
MorphStudio – ExportEngine
MP4 / WebM videó exportálás ffmpeg-en keresztül.
Fallback: cv2.VideoWriter (csak MP4 H.264, ha nincs ffmpeg).

Munkafolyamat:
  1. WarpEngine.generate_frames() → numpy frame-ek listája
  2. Ping-pong módban: frame-ek + megfordított lista
  3. ffmpeg stdin pipe-on kapja a raw RGB frame-eket → kódolja
"""

from __future__ import annotations

import subprocess
import shutil
import sys
from dataclasses import dataclass, field
from typing import Callable, Optional

import cv2
import numpy as np


# ── Beállítások adatszerkezet ─────────────────────────────────

@dataclass
class ExportSettings:
    output_path: str      = ""
    fps:         int      = 24
    n_frames:    int      = 60
    direction:   str      = "pingpong"   # "forward" | "pingpong"
    codec:       str      = "h264"       # "h264" | "h265" | "vp9"
    crf:         int      = 23           # H.264: 18–28  |  VP9: 30–45
    width:       int      = 0            # 0 = eredeti méret megtartása
    height:      int      = 0

    @property
    def total_frames(self) -> int:
        if self.direction == "pingpong":
            return self.n_frames * 2 - 2   # oda + vissza (végpontok nem duplázódnak)
        return self.n_frames

    @property
    def duration_sec(self) -> float:
        return self.total_frames / max(self.fps, 1)

    @property
    def ext(self) -> str:
        return ".webm" if self.codec == "vp9" else ".mp4"


# ── Export engine ─────────────────────────────────────────────

class ExportEngine:
    """
    Videó exportáló motor.

    Használat:
        eng = ExportEngine(warp_engine)
        eng.export(settings, progress_cb=lambda cur, tot, phase: ...)
    """

    def __init__(self, warp_engine):
        self._warp = warp_engine

    # ── Ellenőrzések ─────────────────────────────────────────

    @staticmethod
    def ffmpeg_available() -> bool:
        return shutil.which("ffmpeg") is not None

    @staticmethod
    def ffmpeg_version() -> str:
        try:
            r = subprocess.run(
                ["ffmpeg", "-version"],
                capture_output=True, text=True, timeout=5
            )
            first = r.stdout.splitlines()[0] if r.stdout else ""
            return first
        except Exception:
            return ""

    # ── Fő export ────────────────────────────────────────────

    def export(self,
               settings: ExportSettings,
               progress_cb: Optional[Callable[[int, int, str], None]] = None
               ) -> tuple[bool, str]:
        """
        Videó exportálása a megadott beállítások szerint.

        progress_cb(current, total, phase)
          phase: 'render' | 'encode' | 'done' | 'error'

        Visszatér: (siker: bool, üzenet: str)
        """
        if self._warp._src is None:
            return False, "Nincs betöltött kép."

        if not settings.output_path:
            return False, "Nincs megadva kimeneti fájlnév."

        # Helyes kiterjesztés ellenőrzés / hozzáadás
        path = settings.output_path.strip()
        expected_ext = ".webm" if settings.codec == "vp9" else ".mp4"
        if not path.lower().endswith((".mp4", ".webm", ".mkv", ".mov")):
            path += expected_ext
            settings.output_path = path

        # Kimeneti mappa írhatóság ellenőrzés
        import os
        out_dir = os.path.dirname(path) or "."
        if not os.path.isdir(out_dir):
            return False, f"A kimeneti mappa nem létezik: {out_dir}"
        if not os.access(out_dir, os.W_OK):
            return False, f"A kimeneti mappa nem írható: {out_dir}"

        # 1. Frame-ek generálása
        try:
            frames = self._render_frames(settings, progress_cb)
        except Exception as e:
            return False, f"Renderelési hiba: {e}"

        if not frames:
            return False, "Nem sikerült frame-eket generálni."

        # 2. Kódolás
        try:
            if self.ffmpeg_available():
                ok, msg = self._encode_ffmpeg(frames, settings, progress_cb)
            else:
                ok, msg = self._encode_opencv(frames, settings, progress_cb)
        except Exception as e:
            return False, f"Kódolási hiba: {e}"

        if progress_cb:
            progress_cb(settings.total_frames, settings.total_frames, 'done')

        return ok, msg

    # ── Frame generálás ──────────────────────────────────────

    def _render_frames(self,
                       settings: ExportSettings,
                       progress_cb) -> list[np.ndarray]:
        """Morph frame-ek előállítása (full-res)."""
        n = settings.n_frames
        total = settings.total_frames
        frames: list[np.ndarray] = []

        for i in range(n):
            t = i / max(n - 1, 1)
            frame = self._warp._compute_morph(t, preview=False)
            if frame is None:
                # Fallback: forrás vagy cél kép
                frame = self._warp._src if t < 0.5 else self._warp._tgt
            if frame is None:
                continue

            # Átméretezés ha szükséges
            frame = self._resize_frame(frame, settings)
            frames.append(frame)

            if progress_cb:
                progress_cb(i + 1, total, 'render')

        # Ping-pong: visszafelé (első és utolsó frame nem duplázódik)
        if settings.direction == "pingpong" and len(frames) > 1:
            reverse = frames[-2:0:-1]   # utolsó előtti → második
            frames.extend(reverse)

        return frames

    @staticmethod
    def _resize_frame(frame: np.ndarray, settings: ExportSettings) -> np.ndarray:
        if settings.width <= 0 or settings.height <= 0:
            return frame
        h, w = frame.shape[:2]
        if w == settings.width and h == settings.height:
            return frame
        return cv2.resize(frame, (settings.width, settings.height),
                          interpolation=cv2.INTER_LANCZOS4)

    # ── ffmpeg kódolás ───────────────────────────────────────

    def _encode_ffmpeg(self,
                       frames: list[np.ndarray],
                       settings: ExportSettings,
                       progress_cb) -> tuple[bool, str]:
        """Frame-ek kódolása ffmpeg-en keresztül (stdin pipe)."""
        if not frames:
            return False, "Nincs frame."

        h, w = frames[0].shape[:2]
        total = len(frames)

        # Codec paraméterek
        codec_args = self._codec_args(settings)

        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{w}x{h}",
            "-pix_fmt", "rgb24",
            "-r", str(settings.fps),
            "-i", "pipe:0",
            *codec_args,
            settings.output_path
        ]

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
        except FileNotFoundError:
            return False, "ffmpeg nem található. Telepítsd és add hozzá a PATH-hoz."
        except Exception as e:
            return False, f"ffmpeg indítási hiba: {e}"

        try:
            for i, frame in enumerate(frames):
                if proc.poll() is not None:
                    # ffmpeg korán kilépett – olvassuk ki a hibaüzenetet
                    break
                raw = frame.tobytes()
                try:
                    proc.stdin.write(raw)
                except BrokenPipeError:
                    break
                if progress_cb:
                    progress_cb(i + 1, total, 'encode')

            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass

            stdout, stderr = proc.communicate(timeout=120)

        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return False, "ffmpeg időtúllépés (120 mp)."
        except Exception as e:
            try:
                proc.kill()
            except Exception:
                pass
            return False, f"ffmpeg futtatási hiba: {e}"

        if proc.returncode != 0:
            err = stderr.decode('utf-8', errors='replace')
            # Legfontosabb sor kiemelése (utolsó nem üres sor)
            lines = [l.strip() for l in err.splitlines() if l.strip()]
            short = lines[-1] if lines else err[-300:]
            return False, f"ffmpeg hiba (kód {proc.returncode}):\n{short}"

        return True, f"✔ Exportálva: {settings.output_path}"

    @staticmethod
    def _codec_args(s: ExportSettings) -> list[str]:
        if s.codec == "h264":
            return ["-vcodec", "libx264",
                    "-crf", str(s.crf),
                    "-preset", "medium",
                    "-pix_fmt", "yuv420p"]
        elif s.codec == "h265":
            return ["-vcodec", "libx265",
                    "-crf", str(s.crf),
                    "-preset", "medium",
                    "-pix_fmt", "yuv420p",
                    "-tag:v", "hvc1"]
        elif s.codec == "vp9":
            return ["-vcodec", "libvpx-vp9",
                    "-crf", str(s.crf),
                    "-b:v", "0",
                    "-pix_fmt", "yuv420p"]
        return ["-vcodec", "libx264", "-crf", "23", "-pix_fmt", "yuv420p"]

    # ── OpenCV fallback ──────────────────────────────────────

    def _encode_opencv(self,
                       frames: list[np.ndarray],
                       settings: ExportSettings,
                       progress_cb) -> tuple[bool, str]:
        """OpenCV VideoWriter fallback (csak MP4/H.264)."""
        if not frames:
            return False, "Nincs frame."

        h, w = frames[0].shape[:2]
        total = len(frames)
        path = settings.output_path
        if not path.lower().endswith(".mp4"):
            path = path.rsplit(".", 1)[0] + ".mp4"

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(path, fourcc, settings.fps, (w, h))

        if not writer.isOpened():
            return False, "Nem sikerült megnyitni a VideoWriter-t (mp4v codec)."

        for i, frame in enumerate(frames):
            bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            writer.write(bgr)
            if progress_cb:
                progress_cb(i + 1, total, 'encode')

        writer.release()
        return True, (
            f"Exportálva (OpenCV fallback, ffmpeg nélkül): {path}\n"
            "Megjegyzés: H.265 és WebM csak ffmpeg-gel érhető el."
        )

    # ── GIF exportálás ───────────────────────────────────────

    def export_gif(self,
                   settings: ExportSettings,
                   progress_cb: Optional[Callable[[int, int, str], None]] = None
                   ) -> tuple[bool, str]:
        """
        Animált GIF exportálás Pillow segítségével.
        settings.fps és n_frames alapján, ping-pong támogatással.
        """
        if self._warp._src is None:
            return False, "Nincs betöltött kép."
        if not settings.output_path:
            return False, "Nincs megadva kimeneti fájlnév."

        try:
            from PIL import Image
        except ImportError:
            return False, (
                "Pillow könyvtár nem elérhető.\n"
                "Telepítés: pip install Pillow"
            )

        # 1. Frame-ek generálása
        try:
            frames = self._render_frames(settings, progress_cb)
        except Exception as e:
            return False, f"Renderelési hiba: {e}"

        if not frames:
            return False, "Nem sikerült frame-eket generálni."

        # 2. GIF mentés
        try:
            duration_ms = max(20, int(1000 / max(settings.fps, 1)))
            pil_frames = [Image.fromarray(f) for f in frames]
            pil_frames[0].save(
                settings.output_path,
                save_all=True,
                append_images=pil_frames[1:],
                loop=0,
                duration=duration_ms,
                optimize=False
            )
            n = len(pil_frames)
            size_mb = 0.0
            try:
                import os
                size_mb = os.path.getsize(settings.output_path) / 1024 / 1024
            except Exception:
                pass
            if progress_cb:
                progress_cb(n, n, 'done')
            return True, (
                f"GIF exportálva: {settings.output_path}\n"
                f"{n} kocka  ·  {duration_ms} ms/kocka  ·  ~{size_mb:.1f} MB"
            )
        except Exception as e:
            return False, f"GIF mentési hiba: {e}"

    @staticmethod
    def estimate_gif_size_mb(n_frames: int, w: int, h: int) -> float:
        """Durva GIF méretbecslés (256 szín, RLE)."""
        return n_frames * w * h * 0.5 / 1024 / 1024   # ~50% tömörítés

    # ── Becslés ──────────────────────────────────────────────

    @staticmethod
    def estimate_size_mb(settings: ExportSettings,
                          w: int, h: int) -> float:
        """Durva fájlméret becslés MB-ban (nem pontos, tájékoztató jellegű)."""
        # Bitrate becslés CRF alapján (tapasztalati értékek)
        pixels = w * h
        base_kbps = {
            "h264": max(200, pixels * settings.fps * 0.07 / 1000 / (settings.crf / 20)),
            "h265": max(150, pixels * settings.fps * 0.04 / 1000 / (settings.crf / 20)),
            "vp9":  max(150, pixels * settings.fps * 0.05 / 1000 / (settings.crf / 30)),
        }.get(settings.codec, 500)
        return base_kbps * settings.duration_sec / 8 / 1024  # kbps → MB
