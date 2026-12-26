"""Чистое ядро модели аннотаций — без Qt, под P0-тесты.

Объект аннотации — словарь (просто копировать и снапшотить для undo):
- arrow: {"type", "pts": [(хвост), (сгиб), (острие)], "color", "width"}
- text: {"type", "pos": (x, y) левый верх, "text", "color", "size",
           "rect": (x, y, w, h)} — rect кэширует UI по метрикам шрифта
- blur: {"type", "rect": (x, y, w, h)} — цвета нет, мозаика из кадра
- num: {"type", "pos": (x, y) центр бейджа, "value", "color", "radius"}
- marker: {"type", "pts": [(x, y),...], "color"} — свободное рисование (v0.2),
          ресайза нет, только перетаскивание; < MARKER_MIN_POINTS точек — отмена
- hl: {"type", "rect": (x, y, w, h)} — выделение области (v0.2): жёлтая
          полупрозрачная заливка, цвет ФИКСИРОВАННЫЙ (не за цветом аннотаций)
- frame: {"type", "rect": (x, y, w, h), "color"} — рамка-обводка (v0.2),
          мин. размер MIN_FRAME, иначе отмена

Здесь — только то, что считается без шрифтов и картинок: автономерация,
хит-тесты (клик по объекту, ручки), ресайз за уголок (у прямоугольных
объектов — hl/frame/блюр/текст — за любой из 4 углов, и).
"""

import math

ARROW_HIT_TOL = 6  # допуск клика по линии стрелки, px
ANCHOR_HALF = 4  # половина стороны опорной точки стрелки / уголка, px
MIN_RECT = 24  # минимальная рамка блюра, px (как у выделения)
MIN_ARROW = 12  # стрелка короче — случайный клик, не ставим
NUM_RADIUS = 14  # радиус бейджа номера по умолчанию, px
TEXT_SIZE = 16  # размер шрифта аннотации по умолчанию, px
TEXT_MIN_SIZE = 8  # минимальный кегль при ресайзе, px (ниже — нечитаемо)
TEXT_MAX_SIZE = 160  # максимальный кегль при ресайзе, px

# Маркер (v0.2): цепочка кругов радиуса ~1,75 px, визуально сплошная линия
MARKER_WIDTH = 3.5  # толщина линии росчерка, px (мок v2.13)
MARKER_DOT_RADIUS = 1.75  # радиус кружка на каждой точке, px (мок v2.13)
MARKER_MIN_POINTS = 3  # росчерк короче — случайный клик, не ставим
MARKER_POINT_STEP = 2  # мин. расстояние между точками при сборе, px

# Выделение области (v0.2): фон и обводка жёлтые, фиксированные (мок v2.13)
HL_MIN = 12  # минимальный размер подсветки, px (меньше — отмена)
HL_FILL = (245, 166, 35, 82)  # rgba(245,166,35,.32)
HL_BORDER = (245, 166, 35, 217)  # rgba(245,166,35,.85)
HL_RADIUS = 3  # скругление подсветки, px

# Рамка (v0.2): обводка цвета аннотаций, без заливки (мок v2.13)
FRAME_MIN = 12  # минимальный размер рамки, px (меньше — отмена)
FRAME_BORDER_W = 3  # толщина обводки, px
FRAME_RADIUS = 3  # скругление углов, px

_COLORED = ("arrow", "text", "num", "marker", "frame")  # типы, которым
# попап цвета меняет цвет; hl фиксированно жёлтый — не перекрашивается

# Прямоугольные объекты: ровно 4 угловые ручки, боковых нет.
# Номер — круглый бейдж, у него остаётся один уголок BR.
_RECT_HANDLES = ("spot", "hl", "frame", "blur", "text")


def next_number(objects):
    """Номер следующего шага: максимум существующих + 1, пусто — 1.

    Удаление шага из середины не переиспользует его номер (шаги в
    инструкции не «съезжают»).
    """
    values = [o["value"] for o in objects if o["type"] == "num"]
    return max(values, default=0) + 1


def has_color(obj):
    """Типу объекта попап цвета может назначить цвет (блюр — не может)."""
    return obj["type"] in _COLORED


def has_rect_corners(obj):
    """У объекта 4 угловые ручки: hl/frame/блюр/текст.

    У номера остаётся один уголок BR, у стрелки — опорные точки, у маркера
    ручек нет вовсе.
    """
    return obj["type"] in _RECT_HANDLES


# --- хит-тесты ---

def _dist_to_segment(p, a, b):
    """Расстояние от точки p до отрезка ab."""
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:  # отрезок выродился в точку
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))  # проекция клампится на отрезок
    return ((px - (ax + t * dx)) ** 2 + (py - (ay + t * dy)) ** 2) ** 0.5


def _bezier_point(tail, bend, tip, t):
    """Точка квадратичной кривой Безье: (1-t)²·хвост + 2(1-t)t·сгиб + t²·острие."""
    u = 1.0 - t
    return (
        u * u * tail[0] + 2 * u * t * bend[0] + t * t * tip[0],
        u * u * tail[1] + 2 * u * t * bend[1] + t * t * tip[1],
    )


_BEZIER_STEPS = 16  # сэмплов кривой для хит-теста


def hit_arrow(obj, pos, tol=ARROW_HIT_TOL):
    """Клик попал в стрелку? Стрелка — квадратичная кривая (хвост, сгиб —
    управляющая точка, острие), проверяем расстояние до сэмплов кривой."""
    tail, bend, tip = obj["pts"]
    lim = tol + obj["width"] / 2
    prev = tail
    for step in range(1, _BEZIER_STEPS + 1):
        cur = _bezier_point(tail, bend, tip, step / _BEZIER_STEPS)
        if _dist_to_segment(pos, prev, cur) <= lim:
            return True
        prev = cur
    return False


def object_rect(obj):
    """Охватывающий прямоугольник объекта (любой тип, включая стрелку)."""
    if obj["type"] in ("text", "blur", "hl", "spot", "frame"):
        return obj["rect"]
    if obj["type"] == "num":
        cx, cy = obj["pos"]
        r = obj["radius"]
        return cx - r, cy - r, r * 2, r * 2
    if obj["type"] in ("marker", "arrow"):
        pts = obj["pts"]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    raise ValueError(f"у объекта нет рамки: {obj['type']}")


def hit_marker(obj, pos, tol=ARROW_HIT_TOL):
    """Клик попал в росчерк маркера? Проверяем расстояние до сегментов
    ломаной через все точки (рисуем круги радиуса MARKER_DOT_RADIUS)."""
    pts = obj["pts"]
    lim = tol + obj.get("width", MARKER_WIDTH) / 2
    for i in range(len(pts) - 1):
        if _dist_to_segment(pos, pts[i], pts[i + 1]) <= lim:
            return True
    return False


def hit_object(obj, pos, tol=ARROW_HIT_TOL):
    """Клик по объекту любого типа (рамки — с допуском наружу).

    Рамка-инструмент ловит клик ТОЛЬКО по обводке: пустота внутри —
    «пустое место холста», туда ставятся новые объекты (баг 25.10:
    клик номером внутри красной рамки таскал рамку вместо постановки).
    """
    if obj["type"] == "arrow":
        return hit_arrow(obj, pos, tol)
    if obj["type"] == "marker":
        return hit_marker(obj, pos, tol)
    x, y, w, h = object_rect(obj)
    px, py = pos
    outer = x - tol <= px <= x + w + tol and y - tol <= py <= y + h + tol
    if obj["type"] == "frame":
        inner = obj.get("width", FRAME_BORDER_W) + tol
        inside = (x + inner <= px <= x + w - inner
                  and y + inner <= py <= y + h - inner)
        return outer and not inside
    return outer


def topmost_at(objects, pos, tol=ARROW_HIT_TOL):
    """Индекс верхнего объекта под точкой или None (рисуем снизу вверх —
    поздний в списке = выше)."""
    spot = None
    for i in range(len(objects) - 1, -1, -1):
        if hit_object(objects[i], pos, tol):
            if objects[i]["type"] != "spot":
                return i
            if spot is None:
                spot = i
    return spot


# --- ручки редактирования ---

def hit_arrow_anchor(obj, pos, tol=ANCHOR_HALF + 2):
    """Индекс опорной точки стрелки под кликом (0=хвост, 1=сгиб, 2=острие)."""
    px, py = pos
    for i, (ax, ay) in enumerate(obj["pts"]):
        if abs(px - ax) <= tol and abs(py - ay) <= tol:
            return i
    return None


def corner_point(obj):
    """Правый нижний уголок рамки объекта — ручка ресайза (у номера)."""
    x, y, w, h = object_rect(obj)
    return x + w, y + h


def hit_corner(obj, pos, tol=ANCHOR_HALF + 2):
    """Клик попал в уголок ресайза объекта? (у маркера ресайза нет)"""
    if obj["type"] == "marker":
        return False
    cx, cy = corner_point(obj)
    px, py = pos
    return abs(px - cx) <= tol and abs(py - cy) <= tol


def resize_corner(rect, pos, min_size=MIN_RECT):
    """Новая рамка при тяге за правый нижний уголок; левый верх неподвижен.

    Кламп в экран не нужен: рамки объектов и так живут внутри выделения.
    """
    x, y, _, _ = rect
    px, py = pos
    return x, y, max(min_size, px - x), max(min_size, py - y)


# --- 4 угловые ручки прямоугольных инструментов ---

def rect_corners(rect):
    """Четыре угла рамки по часовой: 0=ЛВ, 1=ПВ, 2=ПН, 3=ЛН."""
    x, y, w, h = rect
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def hit_rect_corner(rect, pos, tol=ANCHOR_HALF + 2):
    """Индекс угловой ручки под кликом (0..3) или None.

    Боковых ручек у прямоугольных инструментов нет: середина стороны
    не попадает ни в один угол.
    """
    px, py = pos
    for i, (cx, cy) in enumerate(rect_corners(rect)):
        if abs(px - cx) <= tol and abs(py - cy) <= tol:
            return i
    return None


def resize_rect_corner(rect, corner, pos, min_size=MIN_RECT):
    """Новая рамка при тяге за угол `corner`; противоположный угол закреплён.

    Две координаты тянущегося угла следуют за курсором, но не ближе
    min_size к закреплённым сторонам (мин. размер соблюдается сдвигом
    границы, а не отказом от ресайза).
    """
    x, y, w, h = rect
    left, top, right, bottom = x, y, x + w, y + h
    px, py = pos
    if corner in (0, 3):  # тянем левую сторону — правая закреплена
        left = min(px, right - min_size)
    else:
        right = max(px, left + min_size)
    if corner in (0, 1):  # тянем верхнюю сторону — нижняя закреплена
        top = min(py, bottom - min_size)
    else:
        bottom = max(py, top + min_size)
    return left, top, right - left, bottom - top


# Ключ свойства, стандарт, шаг, нижний и верхний предел.
# Для мозаики None означает автоматический расчёт при каждом ресайзе.
# Заливка хранит прозрачность в процентах, а прожектор — затемнение.
PARAMS = {
    "arrow": ("width", 3, 1, 1, 40),
    "frame": ("width", FRAME_BORDER_W, 1, 1, 40),
    "marker": ("width", MARKER_WIDTH, 0.5, 0.5, 40),
    "text": ("size", TEXT_SIZE, 2, TEXT_MIN_SIZE, TEXT_MAX_SIZE),
    "num": ("radius", NUM_RADIUS, 2, 10, 60),
    "blur": ("block", None, 2, 8, 10000),
    "hl": ("transparency", 68, 5, 0, 100),
    "spot": ("dim", 50, 5, 0, 100),
}


def step_value(kind, value, steps):
    """0 — сброс. Из авто-режима без объекта начинаем с минимального блока."""
    _, default, step, low, high = PARAMS[kind]
    if steps == 0:
        return default
    if value is None:
        if steps < 0:
            return None
        value = low
    return min(high, max(low, value + step * steps))


def snap_tip(origin, tip, bounds):
    """Проекция на ближайший луч с шагом 45°, без излома у границ."""
    x, y = origin
    dx, dy = tip[0] - x, tip[1] - y
    angle = round(math.atan2(dy, dx) * 4 / math.pi) * math.pi / 4
    i, j = round(math.cos(angle)), round(math.sin(angle))
    distance = round((dx * i + dy * j) / (i * i + j * j))
    if i:
        distance = min(distance, bounds[0] - x if i > 0 else x)
    if j:
        distance = min(distance, bounds[1] - y if j > 0 else y)
    return x + i * max(distance, 0), y + j * max(distance, 0)


def square(origin, pos, bounds, corner=None, minimum=0):
    """При правке стороны не переворачиваются через закреплённый угол."""
    x, y = origin
    west = pos[0] < x if corner is None else corner in (0, 3)
    north = pos[1] < y if corner is None else corner in (0, 1)
    w = x - pos[0] if west else pos[0] - x
    h = y - pos[1] if north else pos[1] - y
    limit = min(x if west else bounds[0] - x, y if north else bounds[1] - y)
    side = max(0, min(limit, max(minimum, w, h)))
    return x - side if west else x, y - side if north else y, side, side
