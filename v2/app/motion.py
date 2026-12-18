"""Camera moves: the crop boxes can glide smoothly to a new place (a pan) or jump there (a snap).

A move stores only where the top left corner of each box goes. Box sizes always come from the style,
so a pan never zooms. Times are seconds from the start of the clip, before pauses are cut out.
The browser preview (web/js/motion.js) uses the same maths.
"""
import uuid

NAMES = ("fill", "top", "bottom", "full")
MIN_GLIDE = 0.3
MAX_MOVES = 60


def _ease(p):
    return p * p * (3 - 2 * p)


def _clamp(value, low, high):
    return max(low, min(high, value))


def primary(style):
    """The box the AI editor steers: the one that shows the main picture."""
    return "bottom" if style["layout"] == "split" else style["layout"]


def active(style):
    return ["top", "bottom"] if style["layout"] == "split" else [style["layout"]]


def clean(moves, length):
    """Checks moves that came from the browser or the AI. Moves never overlap and always stay inside the clip."""
    result, reached = [], 0.0
    for move in sorted((m for m in moves or [] if isinstance(m, dict)), key=lambda m: float(m.get("at", 0))):
        try:
            kind = move["kind"]
            at = _clamp(float(move["at"]), 0.0, max(0.0, length - 0.1))
            positions = {name: {"x": _clamp(float(p["x"]), 0.0, 1.0), "y": _clamp(float(p["y"]), 0.0, 1.0)}
                         for name, p in (move.get("pos") or {}).items() if name in NAMES}
        except (KeyError, TypeError, ValueError):
            continue
        if kind not in ("snap", "glide") or not positions:
            continue
        at = max(at, reached)
        if at >= length - 0.1:
            break
        end = at
        if kind == "glide":
            end = _clamp(float(move.get("end", at + 1.5)), at + MIN_GLIDE, length)
            if end - at < MIN_GLIDE:
                continue
        item = {"id": str(move.get("id") or uuid.uuid4().hex[:8]), "kind": kind,
                "at": round(at, 2), "end": round(end, 2), "pos": positions}
        if move.get("ai"):
            item["ai"] = True
        result.append(item)
        reached = end
        if len(result) >= MAX_MOVES:
            break
    return result


def _limit(box, x, y):
    return min(max(0.0, 1 - box["w"]), max(0.0, x)), min(max(0.0, 1 - box["h"]), max(0.0, y))


def positions_at(style, moves, time):
    """Where each box's top left corner is at this moment."""
    state = {name: (box["x"], box["y"]) for name, box in style["boxes"].items()}
    for move in moves or []:
        if time < move["at"]:
            break
        target = {**state, **{name: (p["x"], p["y"]) for name, p in move["pos"].items() if name in state}}
        if move["kind"] == "snap" or time >= move["end"]:
            state = target
            continue
        k = _ease((time - move["at"]) / (move["end"] - move["at"]))
        return {name: (state[name][0] + (target[name][0] - state[name][0]) * k,
                       state[name][1] + (target[name][1] - state[name][1]) * k) for name in state}
    return state


def boxes_at(style, moves, time):
    return {name: {**box, **dict(zip("xy", _limit(box, *positions_at(style, moves, time)[name])))}
            for name, box in style["boxes"].items()}


def centre_on(box, cx, cy):
    """The top left corner that puts the middle of the box on (cx, cy), kept inside the picture."""
    return _limit(box, cx - box["w"] / 2, cy - box["h"] / 2)


def shifted(moves, length, ranges):
    """The same moves on the timeline of the finished video, after the pauses were cut out."""
    from .cuts import shift

    result = []
    for move in clean(moves, length):
        start, end = shift(move["at"], ranges), shift(move["end"], ranges)
        if move["kind"] == "glide" and end - start < MIN_GLIDE / 2:
            move = {**move, "kind": "snap"}
        result.append({**move, "at": start, "end": end})
    return result


def _number(value):
    return f"{value:.5f}"


def expression(style, moves, name, axis):
    """An ffmpeg expression of the time t that gives one coordinate of one box (as a fraction of the picture)."""
    index = 0 if axis == "x" else 1
    box = style["boxes"][name]
    current = _limit(box, box["x"], box["y"])[index]
    pieces = []
    for move in moves:
        if name not in move["pos"]:
            continue
        target = _limit(box, move["pos"][name]["x"], move["pos"][name]["y"])[index]
        pieces.append((move["at"], _number(current)))
        if move["kind"] == "glide" and target != current:
            progress = f"((t-{_number(move['at'])})/{_number(move['end'] - move['at'])})"
            pieces.append((move["end"], f"{_number(current)}+({_number(target - current)})*{progress}*{progress}*(3-2*{progress})"))
        elif move["kind"] == "glide":
            pieces.append((move["end"], _number(current)))
        current = target
    result = _number(current)
    for until, value in reversed(pieces):
        result = f"if(lt(t,{_number(until)}),{value},{result})"
    return result


def moving(style, moves):
    return any(name in move["pos"] for move in moves for name in active(style))
