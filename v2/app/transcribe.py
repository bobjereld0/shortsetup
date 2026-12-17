from .paths import MODELS


def _run(path, model_name, device, compute, report):
    from faster_whisper import WhisperModel

    model = WhisperModel(model_name, device=device, compute_type=compute, download_root=str(MODELS))
    segments, info = model.transcribe(str(path), word_timestamps=True, vad_filter=True, beam_size=5)
    result = []
    for segment in segments:
        result.append({
            "start": segment.start,
            "end": segment.end,
            "text": segment.text.strip(),
            "words": [{"start": w.start, "end": w.end, "text": w.word.strip()} for w in segment.words or []],
        })
        report("Transcribing", min(1, segment.end / max(info.duration, 1)))
    return result


def transcribe(path, model_name, report):
    report("Loading speech model (first run downloads it)")
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count():
            return _run(path, model_name, "cuda", "float16", report)
    except Exception as error:
        print(f"GPU unavailable, using CPU: {error}")
    return _run(path, model_name, "cpu", "int8", report)
