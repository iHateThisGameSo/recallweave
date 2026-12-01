"""Transcribe short, user-selected audio files with installed local Whisper weights."""
import ctypes
import io
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import sys
import tempfile


FORMATS = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".ogg": "ogg", ".opus": "ogg",
           ".m4a": "mov", ".aac": "aac", ".webm": "matroska"}
BYTE_LIMIT = 24 * 1024 * 1024
SECONDS = 300
TRANSCRIPT_TASK = ("Present the attached transcript in its original language, preserving the words as transcribed. "
                   "Leave speakers unidentified unless the source identifies them. Do not infer the chat user's identity.")
ERRORS = {2: "Local audio decoding or Whisper is unavailable. Attach a UTF-8 transcript instead.",
          3: "Choose a readable audio file with a single audio track.",
          4: "Choose an audio clip of five minutes or less.",
          5: "Whisper found no clear speech in this audio clip.",
          6: "The audio transcript exceeds the 48 KB attachment limit."}


def is_audio(name):
    """Recognize the basename of an attachment successfully decoded by the audio worker."""
    return isinstance(name, str) and Path(name).suffix.lower() in FORMATS


def _installed():
    home = Path.home()
    dedicated = home / ".local/share/recallweave/whisper"
    python = next((p for p in (dedicated / "venv/bin/python", home / ".local/share/gravacao/venv/bin/python",
                               Path(sys.executable)) if p.is_file() and os.access(p, os.X_OK)), None)
    model = dedicated / "model"
    if not (model / "model.bin").is_file():
        cache = home / ".cache/huggingface/hub/models--Systran--faster-whisper-small"
        ref = cache / "refs/main"
        try:
            with ref.open("rb") as f:
                revision = f.read(41).strip()
        except OSError:
            revision = b""
        if re.fullmatch(rb"[0-9a-f]{40}", revision):
            model = cache / "snapshots" / revision.decode("ascii")
    if not python or not all((model / file).is_file() for file in ("model.bin", "tokenizer.json", "config.json")):
        raise ValueError("No local Whisper model is ready. Configure installed Whisper weights or attach a UTF-8 transcript.")
    return python, model


def transcribe(data, suffix, text_limit):
    if suffix not in FORMATS or not data or len(data) > BYTE_LIMIT:
        raise ValueError("Choose a supported audio file of up to 24 MiB.")
    python, model = _installed()
    argv = [str(python), "-I", "-B", str(Path(__file__).resolve()), FORMATS[suffix], str(model),
            str(text_limit), str(os.getpid())]
    env = {"LANG": "C.UTF-8", "HOME": "/nonexistent", "HF_HUB_OFFLINE": "1",
           "TRANSFORMERS_OFFLINE": "1", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "2"}
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(argv, input=data, stdout=output, stderr=subprocess.DEVNULL,
                                    cwd="/", env=env, timeout=180)
        except subprocess.TimeoutExpired:
            raise ValueError("Local Whisper transcription exceeded three minutes. Try a shorter clip.") from None
        if result.returncode:
            raise ValueError(ERRORS.get(result.returncode, "Local Whisper could not transcribe this audio."))
        output.seek(0)
        raw = output.read(text_limit + 1)
        if len(raw) > text_limit:
            raise ValueError(ERRORS[6])
        return raw.decode("utf-8")


def _decode(fmt):
    import av
    import numpy as np

    try:
        # The application supplies bytes, never a URL or a path from media metadata.
        with av.open(io.BytesIO(sys.stdin.buffer.read(BYTE_LIMIT + 1)), format=fmt,
                     options={"protocol_whitelist": "pipe", "enable_drefs": "0", "use_absolute_path": "0"}) as media:
            if len(media.streams.audio) != 1:
                raise SystemExit(3)
            converter = av.AudioResampler(format="s16", layout="mono", rate=16000)
            pcm = bytearray()
            def append(frame):
                for out in converter.resample(frame):
                    if len(pcm) + 2 * out.samples > 2 * 16000 * SECONDS:
                        raise SystemExit(4)
                    pcm.extend(out.to_ndarray().tobytes())
            for frame in media.decode(media.streams.audio[0]):
                append(frame)
            append(None)
            if not pcm:
                raise SystemExit(3)
            return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    except (av.error.FFmpegError, ValueError, OSError, OverflowError):
        raise SystemExit(3) from None


def _worker(fmt, model, text_limit, parent):
    # Stop with the originating desktop, including a close during a long CPU inference.
    if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent:
        raise SystemExit(2)
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from recallweave.isolation import offline_worker
    offline_worker()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (240, 240))
    resource.setrlimit(resource.RLIMIT_AS, (4 * 1024**3, 4 * 1024**3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (text_limit + 1, text_limit + 1))
    try:
        from faster_whisper import WhisperModel
        pcm = _decode(fmt)
        engine = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=2,
                              num_workers=1, local_files_only=True)
        segments, _ = engine.transcribe(pcm, task="transcribe", beam_size=1, vad_filter=True)
        transcript = bytearray()
        for segment in segments:
            words = segment.text.strip().encode("utf-8")
            if words:
                if transcript:
                    transcript.extend(b" ")
                transcript.extend(words)
                if len(transcript) > text_limit:
                    raise SystemExit(6)
        if not transcript:
            raise SystemExit(5)
        sys.stdout.buffer.write(transcript)
    except (ImportError, OSError, RuntimeError, ValueError):
        raise SystemExit(2) from None


if __name__ == "__main__" and len(sys.argv) == 5 and sys.argv[1] in FORMATS.values():
    _worker(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
