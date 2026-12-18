import gc
import os
import subprocess
import time

from .media import probe
from .paths import MODELS
from .store import read_json, write_json

RATE = 16000
PIECE_SECONDS = 300
SEARCH_SECONDS = 30
SIZES = ["medium", "small", "base", "tiny"]
MEMORY_HINTS = ("alloc", "out of memory", "not enough memory")


def _quiet_point(audio):
    import numpy

    window = RATE // 5
    first = len(audio) - SEARCH_SECONDS * RATE
    tail = audio[first:]
    loudness = numpy.abs(tail[:len(tail) // window * window]).reshape(-1, window).mean(axis=1)
    return first + int(loudness.argmin()) * window + window // 2


def _pieces(path, start):
    import numpy

    process = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-i", str(path), "-map", "0:a:0",
         "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    carry = numpy.zeros(0, numpy.float32)
    offset = start
    try:
        while True:
            wanted = PIECE_SECONDS * RATE - len(carry)
            data = process.stdout.read(wanted * 2)
            fresh = numpy.frombuffer(data[:len(data) // 2 * 2], numpy.int16).astype(numpy.float32) / 32768
            audio = numpy.concatenate([carry, fresh])
            if len(fresh) < wanted:
                if len(audio):
                    yield offset, audio, offset + len(audio) / RATE
                break
            cut = _quiet_point(audio)
            yield offset, audio[:cut], offset + cut / RATE
            carry = audio[cut:].copy()
            offset += cut / RATE
        if process.wait():
            raise RuntimeError("The audio in this video could not be read")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def _remaining(seconds):
    if seconds >= 5400:
        return f"about {seconds / 3600:.1f} hours left"
    return f"about {max(1, round(seconds / 60))} min left"


def _run(path, model_name, device, compute, saved, save, report):
    from faster_whisper import WhisperModel
    from faster_whisper.vad import get_speech_timestamps

    model = WhisperModel(
        model_name, device=device, compute_type=compute, download_root=str(MODELS),
        cpu_threads=min(8, max(1, (os.cpu_count() or 2) - 1)))
    total = max(probe(path)["duration"], 1)
    resumed, began = saved["done"], time.monotonic()
    label = "Transcribing"
    report(label, resumed / total)
    for offset, audio, end in _pieces(path, resumed):
        found = []
        if get_speech_timestamps(audio):
            segments, info = model.transcribe(
                audio, language=saved["language"], word_timestamps=True, vad_filter=True, beam_size=5)
            for segment in segments:
                found.append({
                    "start": round(offset + segment.start, 3),
                    "end": round(offset + segment.end, 3),
                    "text": segment.text.strip(),
                    "words": [{"start": round(offset + w.start, 3), "end": round(offset + w.end, 3),
                               "text": w.word.strip()} for w in segment.words or []],
                })
                report(label, min(1, (offset + segment.end) / total))
            if not saved["language"] and info.language_probability > 0.6:
                saved["language"] = info.language
        saved["segments"].extend(found)
        saved["done"] = end
        save(saved)
        if end < total - 1:
            rate = (end - resumed) / max(time.monotonic() - began, 0.001)
            label = f"Transcribing, {_remaining((total - end) / rate)}"
        report(label, min(1, end / total))
    return saved["segments"]


def _lacks_memory(error):
    return isinstance(error, MemoryError) or any(hint in str(error).lower() for hint in MEMORY_HINTS)


def transcribe(path, model_name, partial, report):
    if probe(path)["audio"] is None:
        return []
    saved = read_json(partial, None) or {"done": 0.0, "language": None, "segments": []}

    def save(state):
        write_json(partial, state)

    report("Loading speech model (first run downloads it)")
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count():
            return _run(path, model_name, "cuda", "float16", saved, save, report)
    except Exception as error:
        print(f"GPU unavailable, using CPU: {error}")
        gc.collect()

    lighter = SIZES[SIZES.index(model_name):] if model_name in SIZES else [model_name]
    for size in lighter:
        saved = read_json(partial, None) or saved
        try:
            return _run(path, size, "cpu", "int8", saved, save, report)
        except Exception as error:
            if not _lacks_memory(error) or size == lighter[-1]:
                if _lacks_memory(error):
                    raise RuntimeError("Not enough free memory. Close other programs, then press Retry") from error
                raise
            print(f"Not enough memory for the {size} speech model: {error}")
            report("Low memory, switching to a lighter speech model")
        gc.collect()
