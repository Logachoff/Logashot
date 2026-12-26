"""Чистое позиционирование панели, попапов и тостов — без Qt, под P0-тесты.

Правила из :
- панель — под выделением по центру; у нижнего края экрана перелетает
  наверх (отступ 10 px); по горизонтали клампится с отступом 6 px;
- попап — над кнопкой; у верхнего края — под кнопкой; кламп по горизонтали;
- тост привязан к панели: сверху, если влезает; иначе под панелью —
  панель не перекрывает никогда.

Прямоугольники — кортежи (x, y, w, h), размеры — (w, h), экран — (sx, sy, sw, sh).
"""

PANEL_GAP = 10  # отступ панели от выделения, px
EDGE_MARGIN = 6  # кламп от краёв экрана, px
POPUP_GAP = 6  # отступ попапа от кнопки
TOAST_GAP = 8  # отступ тоста от панели


def _clamp_x(x, w, screen):
    """Кламп левого края блока шириной w в пределы экрана с отступом EDGE_MARGIN."""
    sx, _, sw, _ = screen
    lo = sx + EDGE_MARGIN
    hi = max(lo, sx + sw - w - EDGE_MARGIN)
    return min(max(x, lo), hi)


def panel_place(sel, size, screen):
    """Позиция (x, y) панели: под выделением по центру, флип наверх у нижнего края."""
    x, y, w, h = sel
    pw, ph = size
    _, sy, _, sh = screen
    px = _clamp_x(x + (w - pw) // 2, pw, screen)
    py = y + h + PANEL_GAP
    if py + ph + EDGE_MARGIN > sy + sh:
        py = y - ph - PANEL_GAP
    # не влезло ни снизу, ни сверху — прижать к верху
    py = max(py, sy + EDGE_MARGIN)
    return px, py


def popup_place(btn, size, screen):
    """Позиция (x, y) попапа: над кнопкой; у верхнего края — под кнопкой."""
    bx, by, bw, bh = btn
    pw, ph = size
    _, sy, _, sh = screen
    px = _clamp_x(bx + (bw - pw) // 2, pw, screen)
    py = by - ph - POPUP_GAP
    if py < sy + EDGE_MARGIN:
        py = by + bh + POPUP_GAP
    if py + ph + EDGE_MARGIN > sy + sh:  # совсем высокий попап — кламп снизу
        py = max(sy + EDGE_MARGIN, sy + sh - ph - EDGE_MARGIN)
    return px, py


def toast_place(panel, size, screen):
    """Позиция (x, y) тоста: над панелью; нет места сверху — под панелью.

    Гарантия : тост никогда не перекрывает панель.
    """
    px, py, pw, ph = panel
    tw, th = size
    _, sy, _, _ = screen
    tx = _clamp_x(px + (pw - tw) // 2, tw, screen)
    ty = py - th - TOAST_GAP
    if ty < sy + EDGE_MARGIN:
        ty = py + ph + TOAST_GAP
    return tx, ty


def toolbar_rows(widths, groups, available, reserve=0):
    """Первый подходящий ряд, затем минимальные интервалы и только затем перенос.

    reserve — управление окном справа в последнем ряду полного пина.
    """
    def width(lo, hi, gap):
        return (sum(widths[lo:hi]) + 12 +
                sum(gap + (gap * 6 if groups[i] != groups[i - 1] else 0)
                    for i in range(lo + 1, hi)))

    n = len(widths)
    for gap in (2, 0):
        total = width(0, n, gap)
        if total + reserve <= available:
            return [(0, n, gap, total)]
    # Приоритет переноса между целыми группами, затем баланса строк.
    for gap in (2, 0):
        options = []
        for i in range(1, n):
            a, b = width(0, i, gap), width(i, n, gap)
            options.append(((max(0, max(a, b + reserve) - available), groups[i] == groups[i-1],
                             abs(a - b - reserve)), [(0, i, gap, a), (i, n, gap, b)]))
        score, rows = min(options)
        if not score[0] or gap == 0:
            return rows
