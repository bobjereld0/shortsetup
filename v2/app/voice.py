import subprocess

PITCH = 1.6
CHAIN = f"aresample=48000,asetrate={int(48000 * PITCH)},aresample=48000,atempo={1 / PITCH:.6f}"


def merge(ranges, duration):
    result = []
    for start, end in sorted((float(a), float(b)) for a, b in ranges or []):
        start, end = max(0.0, start), min(duration, end)
        if end - start < 0.1:
            continue
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return [[round(a, 2), round(b, 2)] for a, b in result]


def filters(source, ranges, target):
    inside = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges)
    return [
        f"[{source}]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[plain][high]",
        f"[plain]volume=0:enable='{inside}'[dry]",
        f"[high]{CHAIN},volume=0:enable='not({inside})'[wet]",
        f"[dry][wet]amix=inputs=2:duration=first:normalize=0[{target}]",
    ]


def preview(source, clip, folder):
    target = folder / f"voice_{clip['id']}_{int(clip['start'] * 100)}_{int(clip['end'] * 100)}.wav"
    if not target.exists():
        temporary = target.with_suffix(".part.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", f"{clip['start']:.3f}", "-t", f"{clip['end'] - clip['start']:.3f}",
             "-i", str(source), "-vn", "-af", CHAIN, str(temporary)],
            check=True)
        temporary.replace(target)
    return target
