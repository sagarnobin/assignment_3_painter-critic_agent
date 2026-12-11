"""Shared 200x200 Pillow canvas and the Painter's drawing tools.

Shapes are kept as named objects ("house_1", "sun", ...) and the picture is redrawn
from that list. Erasing or moving an object therefore leaves no marks behind it.
The first word of a name decides its layer, so details added late (such as clouds) still
end up behind the things in front of them.

Tools never raise on bad input: they return "error: ..." so the model can retry.
"""
import io

from PIL import Image, ImageColor, ImageDraw

from config import CANVAS_SIZE

# Back to front. Names that match none of these go with the houses.
LAYERS = [
    ("sky",),
    ("sun",),
    ("cloud",),
    ("mountain_far", "far"),
    ("mountain",),
    ("hill", "forest"),
    ("ground",),
    ("path", "snowdrift", "shadow"),
    ("smoke",),
    ("house",),
    ("pine", "tree", "christmas"),
    ("snowman", "fence", "gift", "lamp"),
    ("snowflake", "snow"),
]

ZOOM = 3  # the agents see the 200x200 canvas enlarged by this much

_image = Image.new("RGB", (CANVAS_SIZE, CANVAS_SIZE), "white")
_scene = {
    "background": (255, 255, 255),
    # name -> list of (kind, corner points, colour, line width), back to front.
    # An erased object keeps its (empty) place, so a redraw lands on the same layer.
    "objects": {},
}


def reset_canvas() -> None:
    """Clear the canvas to white and forget all objects."""
    _scene["background"] = (255, 255, 255)
    _scene["objects"].clear()
    _render()


def get_png_bytes() -> bytes:
    """Return an enlarged copy of the canvas as PNG bytes, so agents can see details."""
    return _to_png(_enlarged())


def get_grid_png_bytes() -> bytes:
    """Return a copy of the canvas with a labelled 50 px grid, as PNG bytes."""
    copy = _enlarged()
    draw = ImageDraw.Draw(copy)
    for pos in range(50, CANVAS_SIZE, 50):
        at = pos * ZOOM
        draw.line((at, 0, at, copy.height), fill="#9e9e9e")
        draw.line((0, at, copy.width, at), fill="#9e9e9e")
        draw.text((at + 2, 0), str(pos), fill="black")
        draw.text((2, at + 1), str(pos), fill="black")
    return _to_png(copy)


def save_png(path) -> None:
    """Save the current canvas as a PNG file."""
    _image.save(path, format="PNG")


def list_objects() -> str:
    """Return one line per object with its name and bounding box, back to front."""
    lines = []
    for name, shapes in _layered():
        if shapes:
            left, top, right, bottom = _box(shapes)
            lines.append(f"- {name}: x {left}-{right}, y {top}-{bottom}")
    return "\n".join(lines) or "(nothing drawn yet)"


def _enlarged():
    return _image.resize((CANVAS_SIZE * ZOOM, CANVAS_SIZE * ZOOM), Image.NEAREST)


def _to_png(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _render() -> None:
    """Redraw the whole picture from the list of objects."""
    _image.paste(_scene["background"], (0, 0, CANVAS_SIZE, CANVAS_SIZE))
    draw = ImageDraw.Draw(_image, "RGBA")  # RGBA mode blends see-through colours
    for _, shapes in _layered():
        for kind, corners, color, width in shapes:
            if kind == "line":
                draw.line(corners, fill=color, width=width)
            elif kind == "gradient":
                _draw_gradient(draw, corners, *color)
            else:
                getattr(draw, kind)(corners, fill=color)


def _layered() -> list:
    """Return (name, shapes) pairs sorted back to front."""

    def layer(item):
        for number, words in enumerate(LAYERS):
            if item[0].startswith(words):
                return number
        return LAYERS.index(("house",))

    return sorted(_scene["objects"].items(), key=layer)  # sorted() keeps ties in order


def _draw_gradient(draw, corners: list, top_color: tuple, bottom_color: tuple) -> None:
    (x1, y1), (x2, y2) = corners
    for y in range(y1, y2 + 1):
        part = (y - y1) / max(1, y2 - y1)
        row = tuple(round(a + (b - a) * part) for a, b in zip(top_color, bottom_color))
        draw.line((x1, y, x2, y), fill=row)


def _add(name: str, kind: str, corners: list, color: tuple, width: int = 0) -> None:
    _scene["objects"].setdefault(_key(name), []).append((kind, corners, color, width))
    _render()


def _key(name: str) -> str:
    key = "_".join(name.strip(" \"'").lower().split())
    if not key:
        raise ValueError("give the object a name")
    return key


def _clip(value) -> int:
    return max(0, min(CANVAS_SIZE - 1, round(float(value))))


def _rgb(color: str) -> tuple:
    # The model sometimes wraps the colour in extra quotes.
    return ImageColor.getrgb(color.strip(" \"'"))


# Raised by bad colours, bad numbers or badly shaped point lists.
_BAD_INPUT = (ValueError, TypeError, AttributeError, OverflowError)


def fill_background(color: str) -> str:
    """Set the colour behind everything, such as the sky. Objects stay in place.

    Args:
        color: Colour name or hex code, for example lightblue or #cfe8f7
    """
    try:
        _scene["background"] = _rgb(color)[:3]
        _render()
    except _BAD_INPUT as e:
        return f"error: {e}"
    return f"filled background {color}"


def draw_rectangle(name: str, x1: int, y1: int, x2: int, y2: int, color: str) -> str:
    """Draw a filled rectangle between two opposite corners.

    Args:
        name: Object this shape belongs to, for example house_1
        x1: Left edge, 0-199.
        y1: Top edge, 0-199.
        x2: Right edge, 0-199.
        y2: Bottom edge, 0-199.
        color: Colour name or hex code, for example #8d6e63
    """
    try:
        x1, x2 = sorted((_clip(x1), _clip(x2)))
        y1, y2 = sorted((_clip(y1), _clip(y2)))
        _add(name, "rectangle", [(x1, y1), (x2, y2)], _rgb(color))
    except _BAD_INPUT as e:
        return f"error: {e}"
    return f"{name}: drew rectangle ({x1},{y1})-({x2},{y2}) {color}"


def draw_gradient(
    name: str, x1: int, y1: int, x2: int, y2: int, top_color: str, bottom_color: str
) -> str:
    """Draw a filled rectangle that fades from one colour at the top to another at the bottom.

    Args:
        name: Object this shape belongs to, for example sky or ground
        x1: Left edge, 0-199.
        y1: Top edge, 0-199.
        x2: Right edge, 0-199.
        y2: Bottom edge, 0-199.
        top_color: Colour name or hex code at the top.
        bottom_color: Colour name or hex code at the bottom.
    """
    try:
        x1, x2 = sorted((_clip(x1), _clip(x2)))
        y1, y2 = sorted((_clip(y1), _clip(y2)))
        colors = (_rgb(top_color)[:3], _rgb(bottom_color)[:3])
        _add(name, "gradient", [(x1, y1), (x2, y2)], colors)
    except _BAD_INPUT as e:
        return f"error: {e}"
    return f"{name}: drew gradient ({x1},{y1})-({x2},{y2}) {top_color} to {bottom_color}"


def draw_ellipse(name: str, cx: int, cy: int, rx: int, ry: int, color: str) -> str:
    """Draw a filled ellipse or circle. Use a radius of 1 to 3 for small dots.

    Args:
        name: Object this shape belongs to, for example sun
        cx: Centre x, 0-199.
        cy: Centre y, 0-199.
        rx: Horizontal radius in pixels.
        ry: Vertical radius in pixels.
        color: Colour name or hex code, for example gold
    """
    try:
        cx, cy, rx, ry = _clip(cx), _clip(cy), _clip(rx), _clip(ry)
        _add(name, "ellipse", [(cx - rx, cy - ry), (cx + rx, cy + ry)], _rgb(color))
    except _BAD_INPUT as e:
        return f"error: {e}"
    return f"{name}: drew ellipse at ({cx},{cy}) radius {rx}x{ry} {color}"


def draw_line(
    name: str, x1: int, y1: int, x2: int, y2: int, color: str, width: int = 2
) -> str:
    """Draw a straight line between two points.

    Args:
        name: Object this shape belongs to, for example path
        x1: Start x, 0-199.
        y1: Start y, 0-199.
        x2: End x, 0-199.
        y2: End y, 0-199.
        color: Colour name or hex code.
        width: Line thickness in pixels.
    """
    try:
        # Start and end are not sorted here: that would flip the slope.
        x1, y1, x2, y2 = _clip(x1), _clip(y1), _clip(x2), _clip(y2)
        width = max(1, _clip(width))
        _add(name, "line", [(x1, y1), (x2, y2)], _rgb(color), width)
    except _BAD_INPUT as e:
        return f"error: {e}"
    return f"{name}: drew line ({x1},{y1})-({x2},{y2}) {color} width {width}"


def draw_polygon(name: str, points: list[list[int]], color: str) -> str:
    """Draw a filled polygon, for example a triangle for a mountain, roof or tree.

    Args:
        name: Object this shape belongs to, for example mountain_1
        points: At least 3 [x, y] points, for example [[10,150],[60,60],[110,150]].
        color: Colour name or hex code.
    """
    try:
        corners = [(_clip(x), _clip(y)) for x, y in points]
        if len(corners) < 3:
            return "error: a polygon needs at least 3 [x, y] points"
        _add(name, "polygon", corners, _rgb(color))
    except _BAD_INPUT as e:
        return f"error: {e}"
    return f"{name}: drew polygon with {len(corners)} points {color}"


def erase_object(name: str) -> str:
    """Remove one whole object cleanly. Whatever is behind it becomes visible again.

    Args:
        name: Name of the object to remove, for example house_1
    """
    try:
        _find(name).clear()
    except _BAD_INPUT as e:
        return f"error: {e}"
    _render()
    return f"erased {name}"


def move_object(name: str, x: int, y: int) -> str:
    """Move one whole object to a new place without redrawing it.

    The object is kept inside the canvas.

    Args:
        name: Name of the object to move, for example house_1
        x: New left edge of the object, 0-199.
        y: New top edge of the object, 0-199.
    """
    try:
        shapes = _find(name)
        left, top, right, bottom = _box(shapes)
        dx = max(0, min(round(float(x)), CANVAS_SIZE - 1 - (right - left))) - left
        dy = max(0, min(round(float(y)), CANVAS_SIZE - 1 - (bottom - top))) - top
        shapes[:] = [
            (kind, [(px + dx, py + dy) for px, py in corners], color, width)
            for kind, corners, color, width in shapes
        ]
    except _BAD_INPUT as e:
        return f"error: {e}"
    _render()
    left, top, right, bottom = _box(shapes)
    return f"moved {name}, now at x {left}-{right}, y {top}-{bottom}"


def _box(shapes: list) -> tuple:
    """Return left, top, right, bottom of an object."""
    points = [p for _, corners, _, _ in shapes for p in corners]
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


def _find(name: str) -> list:
    """Return the shapes of an existing object."""
    shapes = _scene["objects"].get(_key(name))
    if not shapes:
        known = ", ".join(n for n, s in _scene["objects"].items() if s)
        raise ValueError(f"no object named {name}. Objects: {known}")
    return shapes


PAINTER_TOOLS = [
    fill_background,
    draw_rectangle,
    draw_gradient,
    draw_ellipse,
    draw_line,
    draw_polygon,
    erase_object,
    move_object,
]
