HOLD = 0.3


def words_between(segments, start, end):
    words = []
    for segment in segments:
        for word in segment["words"]:
            middle = (word["start"] + word["end"]) / 2
            if start <= middle <= end and word["text"]:
                words.append({
                    "start": round(max(0, word["start"] - start), 3),
                    "end": round(min(end, word["end"]) - start, 3),
                    "text": word["text"],
                })
    return words


def tidy(words):
    result = []
    for word in sorted(words, key=lambda w: w["start"]):
        start = max(word["start"], result[-1]["start"] + 0.05) if result else max(0, word["start"])
        if result:
            result[-1]["end"] = min(result[-1]["end"], start)
        result.append({"start": start, "end": max(word["end"], start + 0.05), "text": word["text"]})
    return result


def group(words, size):
    lines, line = [], []
    for word in words:
        if line and (len(line) >= size or word["start"] - line[-1]["end"] > 0.6):
            lines.append(line)
            line = []
        line.append(word)
    if line:
        lines.append(line)
    return lines


def _time(centiseconds):
    total = max(0, centiseconds)
    return f"{total // 360000}:{total // 6000 % 60:02d}:{total // 100 % 60:02d}.{total % 100:02d}"


def _color(value):
    return f"&H{value[5:7]}{value[3:5]}{value[1:3]}&"


def _escape(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def document(style, size, outline, events):
    return (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Caption,{style},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,{outline},2,5,60,60,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events) + "\n"
    )


def title(text, font, color):
    body = _escape(text.upper())
    size = 150 if len(body) < 24 else 124 if len(body) < 44 else 100
    event = f"Dialogue: 0,0:00:00.00,0:00:10.00,Caption,,0,0,0,,{{\\pos(540,520)\\c{_color(color)}}}{body}"
    return document(font, size, 12, [event])


def ass(words, style):
    events = []
    lines = group(tidy(words), int(style["words"]))
    position = f"{{\\pos(540,{round(style['y'] * 1920)})}}"
    for number, line in enumerate(lines):
        line_end = line[-1]["end"] + HOLD
        if number + 1 < len(lines):
            line_end = min(line_end, lines[number + 1][0]["start"])
        for index, word in enumerate(line):
            start = round(word["start"] * 100)
            end = round((line[index + 1]["start"] if index + 1 < len(line) else line_end) * 100)
            if end <= start:
                continue
            parts = []
            for other_position, other in enumerate(line):
                text = _escape(other["text"].upper() if style["uppercase"] else other["text"])
                color = style["highlight"] if other_position == index else style["color"]
                parts.append(f"{{\\c{_color(color)}}}{text}")
            events.append(f"Dialogue: 0,{_time(start)},{_time(end)},Caption,,0,0,0,,{position}{' '.join(parts)}")
    return document(style["font"], int(style["size"]), 7, events)
