PAD = 0.12


def removed(words, duration, settings, restored=()):
    if not settings["enabled"] or not words:
        return []
    limit = max(0.3, float(settings["gap"]))
    ordered = sorted(words, key=lambda w: w["start"])
    gaps = [(0.0, ordered[0]["start"])]
    reached = ordered[0]["end"]
    for word in ordered[1:]:
        if word["start"] > reached:
            gaps.append((reached, word["start"]))
        reached = max(reached, word["end"])
    gaps.append((reached, duration))
    ranges = []
    for start, end in gaps:
        if end - start < limit or any(start - 0.05 <= point <= end for point in restored):
            continue
        low = 0.0 if start <= 0 else start + PAD
        high = duration if end >= duration else end - PAD
        if high - low > 0.15:
            ranges.append([round(low, 3), round(high, 3)])
    return ranges


def kept(ranges, duration):
    result, position = [], 0.0
    for start, end in ranges:
        if start - position > 0.05:
            result.append((position, start))
        position = end
    if duration - position > 0.05:
        result.append((position, duration))
    return result or [(0.0, duration)]


def shift(time, ranges):
    return time - sum(max(0, min(time, end) - start) for start, end in ranges)


def remap(words, ranges):
    return [{**w, "start": shift(w["start"], ranges), "end": shift(w["end"], ranges)} for w in words]
