import gc
import subprocess
from pathlib import Path

from . import resources, store
from .paths import MODELS

RATE = 16000
CHUNK = 300
OVERLAP = 5
SMALLER = {"medium": "small", "small": "base", "base": "tiny"}


def _duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    try:
        return float(result.stdout)
    except ValueError:
        return 0


def _windows(path, first):
    """Decode the audio one window at a time so memory use does not depend on the video length."""
    import numpy

    process = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-nostdin", "-ss", str(first * CHUNK), "-i", str(path),
         "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    step, size = CHUNK * RATE * 4, (CHUNK + OVERLAP) * RATE * 4
    buffer, index = b"", first
    try:
        while True:
            data = process.stdout.read(size - len(buffer))
            buffer += data
            last = len(buffer) < size
            yield index, numpy.frombuffer(buffer, dtype="<f4", count=len(buffer) // 4).copy(), last
            if last:
                return
            buffer = buffer[step:]
            index += 1
    finally:
        process.kill()
        process.wait()


def _run(path, model_name, device, compute, duration, report):
    from faster_whisper import WhisperModel

    partial = path.with_name("transcript.partial.json")
    saved = store.read_json(partial, {})
    done = saved.get("done", 0) if saved.get("chunk") == CHUNK else 0
    result = saved.get("segments", []) if done else []
    model = WhisperModel(model_name, device=device, compute_type=compute, download_root=str(MODELS),
                         cpu_threads=resources.threads() if device == "cpu" else 0)
    total = max(duration, 1)
    for index, samples, last in _windows(path, done):
        offset = index * CHUNK
        end = None if last else offset + CHUNK
        if len(samples) >= RATE // 10:
            segments, _ = model.transcribe(samples, word_timestamps=True, vad_filter=True, beam_size=5)
            for segment in segments:
                middle = offset + (segment.start + segment.end) / 2
                if middle < offset or (end is not None and middle >= end):
                    continue
                result.append({
                    "start": offset + segment.start,
                    "end": offset + segment.end,
                    "text": segment.text.strip(),
                    "words": [{"start": offset + w.start, "end": offset + w.end, "text": w.word.strip()}
                              for w in segment.words or []],
                })
                report("Transcribing", min(1, (offset + segment.end) / total))
        del samples
        gc.collect()
        store.write_json(partial, {"chunk": CHUNK, "done": index + 1, "segments": result})
    return result


def _out_of_memory(error):
    text = str(error).lower()
    return isinstance(error, MemoryError) or "memory" in text or "alloc" in text


def transcribe(path, model_name, report, duration=0, allow_gpu=True, allow_cpu=True):
    path = Path(path)
    duration = duration or _duration(path)
    report("Loading speech model (first run downloads it)")
    result = None
    if allow_gpu:
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count():
                result = _run(path, model_name, "cuda", "float16", duration, report)
        except Exception as error:
            print(f"GPU unavailable, using CPU: {error}")
    if result is None and not allow_cpu:
        raise RuntimeError("The graphics card could not be used and the processor is switched off for helping")
    name = model_name
    while result is None:
        try:
            result = _run(path, name, "cpu", "int8", duration, report)
        except Exception as error:
            if name not in SMALLER or not _out_of_memory(error):
                raise
            name = SMALLER[name]
            print(f"Not enough memory, switching to the {name} speech model: {error}")
            report(f"Not enough memory, switching to the {name} speech model")
    path.with_name("transcript.partial.json").unlink(missing_ok=True)
    return result
