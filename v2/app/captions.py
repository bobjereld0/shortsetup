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


def _time(seconds):
    total = max(0, round(seconds * 100))
    return f"{total // 360000}:{total // 6000 % 60:02d}:{total // 100 % 60:02d}.{total % 100:02d}"


def _color(value):
    return f"&H{value[5:7]}{value[3:5]}{value[1:3]}&"


def _escape(text):
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def ass(words, style):
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Caption,{style['font']},{int(style['size'])},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,7,2,5,60,60,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = []
    lines = group(words, int(style["words"]))
    for number, line in enumerate(lines):
        following = lines[number + 1][0]["start"] if number + 1 < len(lines) else line[-1]["end"] + 0.4
        line_end = min(line[-1]["end"] + 0.4, following)
        for index, word in enumerate(line):
            start = word["start"]
            end = line[index + 1]["start"] if index + 1 < len(line) else line_end
            parts = []
            for position, other in enumerate(line):
                text = _escape(other["text"].upper() if style["uppercase"] else other["text"])
                color = style["highlight"] if position == index else style["color"]
                parts.append(f"{{\\c{_color(color)}}}{text}")
            events.append(
                f"Dialogue: 0,{_time(start)},{_time(max(end, start + 0.01))},Caption,,0,0,0,,"
                f"{{\\pos(540,{round(style['y'] * 1920)})}}{' '.join(parts)}"
            )
    return header + "\n".join(events) + "\n"
