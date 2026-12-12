"""Глобальная горячая клавиша захвата через библиотеку keyboard.

Формат сочетания — как у keyboard («ctrl+alt+x», «print screen»); дефолт —
PrtScr (возврат обязательства 16.10). Сочетание настраивается в попапе
настроек и применяется без перезапуска: HotkeyListener.reload пересоздаёт
хуки из settings (фича v0.2). Тумблер «Перехватывать PrtScr у Windows»:
включён — PrtScr запускает захват LogaShot и системный снимок подавляется
(suppress); выключен — PrtScr живёт у системы, LogaShot реагирует только
на своё сочетание.

keyboard вызывает колбэки из своего потока — в Qt переводим сигналом,
который доставляется в главный поток (queued connection).
Win+Shift+S и Alt+PrtScr не трогаем (утверждённый проект клавиш).

PrtScr ставим не по имени «print screen»: в таблицах keyboard это имя
раскрывается в scan-коды 84 и 55, а scan 55 — ещё и NumPad-*. Поэтому PrtScr
ловим низкоуровневым хуком и отсекаем события цифрового блока (баг Б2.1).
Символ «*» с основной клавиатуры — это Shift+8; записываем его физической
клавишей, чтобы он не пересекался с NumPad-*.

Русская раскладка: имя клавиши берём по Qt-коду (физическая клавиша), а не по
символу из event.text; сочетание храним латиницей («alt+z», не «alt+я») —
иначе при старте с английской раскладкой хук не встаёт (баг Б2.4).

Тихий скриншот всех экранов — второй, независимый хоткей: хуки для
него строит quiet_hooks_for, сигнал — quiet. Модификаторы сочетания с PrtScr
сверяются «ровно» (prtscr_hit): Shift+PrtScr уходит тихому захвату и не
открывает оверлей по одиночному PrtScr.

Живучесть хука (хотфикс 0.5.1): Windows молча снимает
WH_KEYBOARD_LL, если колбэк не уложился в LowLevelHooksTimeout, а поток
слушателя keyboard при этом жив и молчит. Поэтому колбэк только считает
события (heartbeat), а QTimer-watchdog сравнивает метку последнего события
с активностью пользователя (GetLastInputInfo) и переустанавливает хуки.
Диагностика — в %TEMP%\\LogaShot_hotkey.log.

Подавление своего сочетания — своё, точное : матчер `_ComboHook`
гасит только финальную клавишу, модификаторы проходят сквозь. Библиотечный
`suppress=True` не используем: он блокирует физическое нажатие модификаторов
и досылает вставленное нажатие, из-за чего Shift/Alt «залипают» в чужих
приложениях (разбор — отчёт). Подавление PrtScr — отдельный путь
(`_on_prtscr_event`, scan 55 без NumPad), он не менялся.
"""

import ctypes
import os
import time
from pathlib import Path

import keyboard
from PySide6.QtCore import QObject, Qt, QTimer, Signal

import settings

_MODIFIER_KEYS = {
    Qt.Key.Key_Control: "ctrl",
    Qt.Key.Key_Alt: "alt",
    Qt.Key.Key_Shift: "shift",
    Qt.Key.Key_Meta: "win",
}
_MODIFIER_ORDER = ("ctrl", "alt", "shift", "win")  # порядок в подписи сочетания

# Как называют клавиши keyboard и как показываем в интерфейсе
_SPECIAL_KEYS = {
    Qt.Key.Key_Print: ("print screen", "PrtScr"),
    Qt.Key.Key_Space: ("space", "Space"),
    Qt.Key.Key_Tab: ("tab", "Tab"),
    Qt.Key.Key_Backtab: ("tab", "Shift+Tab"),
    Qt.Key.Key_Insert: ("insert", "Ins"),
    Qt.Key.Key_Delete: ("delete", "Del"),
    Qt.Key.Key_Home: ("home", "Home"),
    Qt.Key.Key_End: ("end", "End"),
    Qt.Key.Key_PageUp: ("page up", "PgUp"),
    Qt.Key.Key_PageDown: ("page down", "PgDn"),
    Qt.Key.Key_Up: ("up", "↑"),
    Qt.Key.Key_Down: ("down", "↓"),
    Qt.Key.Key_Left: ("left", "←"),
    Qt.Key.Key_Right: ("right", "→"),
    Qt.Key.Key_Backspace: ("backspace", "Backspace"),
    Qt.Key.Key_Escape: ("esc", "Esc"),
    Qt.Key.Key_Return: ("enter", "Enter"),
    Qt.Key.Key_Enter: ("enter", "Enter"),
    Qt.Key.Key_CapsLock: ("caps lock", "CapsLock"),
    Qt.Key.Key_NumLock: ("num lock", "NumLock"),
    Qt.Key.Key_ScrollLock: ("scroll lock", "ScrollLock"),
}
for _i in range(1, 13):  # F1..F12
    _SPECIAL_KEYS[Qt.Key(0x01000030 + _i - 1)] = (f"f{_i}", f"F{_i}")

# NumPad-* в keyboard — «num *» (scan 55), а символ «*» на основной клавиатуре
# печатается как Shift+8. Имя «*» в keyboard раскрывается в оба scan-кода
# (55 и 9) — так хук на символ ловил NumPad-* (баг Б2.1), поэтому разводим имена.
_NUMPAD_KEYS = {
    Qt.Key.Key_Asterisk: ("num *", "Num *"),
}
_SHIFTED_KEYS = {  # символы основной клавиатуры: подпись = физическая клавиша
    Qt.Key.Key_Asterisk: ("8", "8"),
}

# Раскладка ЙЦУКЕН (Windows): буква кириллицей → имя физической клавиши QWERTY.
# keyboard строит таблицу имён по активной раскладке на старте, поэтому запись
# «alt+я» при английской раскладке не разрешается в хук (баг Б2.4). Имена
# латинских букв keyboard выводит из виртуального кода клавиши — они есть в
# любой раскладке, поэтому сочетание храним только ими.
_RU_LAYOUT = {
    "й": "q", "ц": "w", "у": "e", "к": "r", "е": "t", "н": "y", "г": "u",
    "ш": "i", "щ": "o", "з": "p",
    "ф": "a", "ы": "s", "в": "d", "а": "f", "п": "g", "р": "h", "о": "j",
    "л": "k", "д": "l",
    "я": "z", "ч": "x", "с": "c", "м": "v", "и": "b", "т": "n", "ь": "m",
}

# PrtScr и NumPad-* делят scan-код 55 — различаем их по признаку цифрового блока.
PRTSCR_SCAN_CODE = 55
PRTSCR_COMBO = "print screen"

# --- : heartbeat, watchdog и лог хоткеев ---
HOOK_LOG_NAME = "LogaShot_hotkey.log"
HOOK_LOG_MAX_BYTES = 512 * 1024   # держим два файла: лог живёт годами
WATCHDOG_INTERVAL_MS = 25_000     # шаг проверки (20–30 с)
HOOK_SILENCE_SEC = 60.0           # столько тишины при активном пользователе = хук снят
USER_IDLE_SEC = 30.0              # ввод был раньше — пользователь неактивен, хук не виноват
REINSTALL_GAP_SEC = 30.0          # переустановка не чаще раза в 30 с
INSTALL_RETRY_SEC = 5.0           # повтор установки после ошибки
HEARTBEAT_LOG_SEC = 300.0         # строка «хук жив» не чаще раза в 5 минут
WM_NULL = 0x0000                  # пробуждение GetMessage при остановке потока
WM_QUIT = 0x0012                  # штатный выход из цикла сообщений keyboard


def key_name(key, text="", keypad=False):
    """Имя клавиши для keyboard и подписи для UI; None — модификатор без клавиши.

    keypad (Qt.KeypadModifier) отделяет цифровой блок: NumPad-* — «num *»,
    «*» с основной клавиатуры — физическая клавиша Shift+8 (Shift добавляет
    normalize_combo).
    """
    if key in _MODIFIER_KEYS:
        return None  # одиночный модификатор — не клавиша
    if key in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[key]
    if keypad and key in _NUMPAD_KEYS:
        return _NUMPAD_KEYS[key]
    if not keypad and key in _SHIFTED_KEYS:
        return _SHIFTED_KEYS[key]
    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z or Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        name = chr(key).lower()
        return name, name.upper()
    if 0x0400 <= key <= 0x04FF:
        # буква кириллицей — запись при русской раскладке; берём физическую
        # клавишу по Qt-коду, а не символ из event.text (баг Б2.4)
        name = _RU_LAYOUT.get(chr(key).lower())
        # знаковые клавиши (ж, х, ъ, э, б, ю, ё) стабильного имени в таблицах
        # keyboard не имеют — сочетание не принимаем, иначе хук сломается
        return (name, name.upper()) if name else (None, None)
    if text and text.isprintable() and len(text) == 1:
        return text.lower(), text.upper()
    return None, None  # неизвестная клавиша — не принимаем


def normalize_combo(key, modifiers, text="", keypad=False):
    """Сочетание из Qt-события в формат keyboard: «ctrl+alt+x».

    Возвращает (combo, label): combo — для хуков keyboard и настроек,
    label — человекочитаемая подпись. (None, None), если клавиша не задана
    (нажали только модификатор) или неизвестна — ждём дальше.
    keypad=True (клавиша цифрового блока) разводит NumPad-* и символ «*».
    """
    mods = sorted(
        (_MODIFIER_KEYS[m] for m in modifiers if m in _MODIFIER_KEYS),
        key=_MODIFIER_ORDER.index,
    )
    named = key_name(key, text, keypad)
    if named is None or named[0] is None:
        return None, None
    name, _ = named
    parts = mods + [name]
    return "+".join(parts), combo_label("+".join(parts))


def combo_label(combo):
    """Человекочитаемая подпись сочетания: «print screen» → «PrtScr»."""
    parts = combo.split("+")
    label = []
    for part in parts:
        if part == "print screen":
            label.append("PrtScr")
        elif len(part) == 1:
            label.append(part.upper())
        else:
            label.append(part.capitalize())
    return "+".join(label)


def physical_combo(combo):
    """Сочетание из настроек → имена физических клавиш (кириллица → латиница).

    Старые записи, сделанные при русской раскладке («alt+я»), приводим к
    «alt+z», иначе хук не встанет при старте с английской раскладкой (баг
    Б2.4). Служебные имена («print screen», «num *») и латиница не меняются.
    """
    return "+".join(
        _RU_LAYOUT.get(part.lower(), part) if len(part) == 1 else part
        for part in combo.split("+")
    )


def hooks_for(capture_combo, suppress_prtscr):
    """Какие глобальные хуки ставить: [(сочетание, подавлять_системное)].

    Чистая функция — логика пересоздания хуков под тестом.
    - своё сочетание с suppress=True (модификаторы не уходят в приложение);
    - сочетание == PrtScr: подавляем системный снимок, только если тумблер
      включён (выключен — PrtScr живёт у системы целиком);
    - тумблер включён и сочетание ≠ PrtScr — PrtScr тоже хук с подавлением:
      запускает захват LogaShot, системный снимок Windows не откроется.
    """
    if capture_combo == PRTSCR_COMBO:
        return [(PRTSCR_COMBO, suppress_prtscr)]
    hooks = [(capture_combo, True)]
    if suppress_prtscr:
        hooks.append((PRTSCR_COMBO, True))
    return hooks


def quiet_hooks_for(quiet_combo):
    """Хуки тихого скриншота всех экранов : [(сочетание, подавлять)].

    Перехватывается ровно записанное сочетание — тумблер «Перехватывать
    PrtScr у Windows» на тихий хоткей не влияет; системный снимок Windows
    по этому сочетанию не открывается (Shift+PrtScr у Windows — свой снимок).
    """
    return [(quiet_combo, True)]


def combo_modifiers(combo):
    """Модификаторы сочетания в каноническом порядке: «shift+print screen» → («shift»)."""
    return tuple(part for part in combo.split("+") if part in _MODIFIER_ORDER)


def prtscr_hit(combo, event, pressed):
    """Сработало ли сочетание с PrtScr у этого события.

    pressed — предикат «клавиша зажата» (keyboard.is_pressed). Модификаторы
    сверяем по набору «ровно» — как у keyboard.add_hotkey: Shift+PrtScr не
    запускает захват по одиночному PrtScr, а уходит тихому сочетанию.
    """
    if not is_prtscr_event(event.scan_code, event.is_keypad):
        return False
    required = set(combo_modifiers(combo))
    held = {name for name in _MODIFIER_ORDER if pressed(name)}
    return required == held


def taken_by(combo, capture_combo, quiet_combo):
    """Кем занято сочетание: «capture» | «quiet» | None (дубли запрещены)."""
    if combo == capture_combo:
        return "capture"
    if combo == quiet_combo:
        return "quiet"
    return None


def is_prtscr_event(scan_code, is_keypad):
    """Настоящий PrtScr: scan 55 без признака цифрового блока.

    NumPad-* тоже даёт scan 55, но keyboard помечает его is_keypad=True;
    нажатие NumPad-* не должно запускать захват (баг Б2.1).
    """
    return scan_code == PRTSCR_SCAN_CODE and not is_keypad


# --- : свой матчер сочетания (точное подавление финальной клавиши) ---

_MODIFIER_SCANS = None


def modifier_scans():
    """scan-коды модификаторов → имя в терминах сочетаний (ctrl/alt/shift/win).

    Таблица строится из keyboard (там же, где библиотека берёт scan-коды для
    hotkey), поэтому код модификатора в событии и в сочетании совпадают.
    Кэш на процесс: раскладка и таблицы keyboard меняются только при импорте.
    """
    global _MODIFIER_SCANS
    if _MODIFIER_SCANS is None:
        table = {}
        for name in _MODIFIER_ORDER:
            try:
                codes = keyboard.key_to_scan_codes(name)
            except (ValueError, KeyError):
                continue
            for code in codes:
                table[code] = name
        _MODIFIER_SCANS = table
    return _MODIFIER_SCANS


class _ComboHook:
    """Матчер своего сочетания: гасит только финальную клавишу.

    Библиотечный suppress у add_hotkey не используем: он блокирует физическое
    нажатие модификаторов и на отпускании досылает вставленное нажатие —
    отсюда залипающий Shift (разбор — отчёт). Здесь свой учёт: все
    события проходят сквозь, кроме нажатия и отпускания финальной клавиши
    в момент, когда набор зажатых модификаторов совпадает с сочетанием.
    Автоповтор финальной клавиши гасим, но действие не повторяем: одно
    нажатие — одно срабатывание.
    """

    def __init__(self, combo, action):
        parts = combo.split("+")
        keys = [part for part in parts if part not in _MODIFIER_ORDER]
        if not keys:
            raise ValueError(f"в сочетании нет клавиши: {combo}")
        self.combo = combo
        self._action = action
        self._required = set(combo_modifiers(combo))
        self._final_name = keys[-1]
        self._final = set(keyboard.key_to_scan_codes(self._final_name))
        # «num *» и PrtScr делят scan 55 — цифровой блок отличаем по флагу
        self._keypad_only = self._final_name.startswith("num ")
        self._modifiers = modifier_scans()
        self._held = set()     # имена зажатых модификаторов
        self._down = set()     # scan-коды зажатой финальной клавиши
        self._blocked = set()  # сканы, чьё нажатие мы погасили

    def __call__(self, event):
        """True — событие идёт дальше, False — подавлено (колбэк-хук keyboard)."""
        code = event.scan_code
        name = self._modifiers.get(code)
        if name is not None:
            # модификаторы проходят всегда: их блокировка и была причиной
            # залипания Shift/Alt в библиотечном suppress
            if event.event_type == keyboard.KEY_DOWN:
                self._held.add(name)
            else:
                self._held.discard(name)
            return True
        if code not in self._final:
            return True
        if self._keypad_only and not event.is_keypad:
            return True  # PrtScr на том же scan-коде — не наше сочетание
        if event.event_type != keyboard.KEY_DOWN:
            self._down.discard(code)
            if code in self._blocked:
                self._blocked.discard(code)
                return False  # отпускание погашенного нажатия — тоже гасим
            return True
        repeat = code in self._down
        self._down.add(code)
        if repeat:
            return code not in self._blocked  # автоповтор гасим, второй раз не срабатываем
        if self._held != self._required:
            return True  # не то сочетание — клавиша нужна приложению
        self._blocked.add(code)
        self._action()
        return False


# --- : часы, активность пользователя, лог и решение watchdog ---

def _now():
    """Монотонные часы heartbeat/watchdog (монотонные — не зависят от перевода
    системного времени; в тестах подменяются)."""
    return time.monotonic()


class _LastInputInfo(ctypes.Structure):
    """LASTINPUTINFO: тик последнего ввода клавиатуры/мыши в системе."""

    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def system_idle_seconds():
    """Сколько секунд назад в системе был последний ввод (GetLastInputInfo).

    Так watchdog отличает «пользователь не работает» от «хук снят»: ночью
    и на заблокированном экране событий нет по делу. Если API недоступен —
    считаем пользователя активным: лучше лишняя переустановка, чем мёртвые
    хоткеи.
    """
    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    try:
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        ticks = ctypes.windll.kernel32.GetTickCount()
    except (AttributeError, OSError):
        return 0.0
    # GetTickCount переполняется через 49,7 суток — разницу берём по модулю 32 бита
    return ((ticks - info.dwTime) & 0xFFFFFFFF) / 1000.0


def keyboard_activity_since_last_check():
    """Best-effort признак клавиатуры с прошлого baseline; None — ошибка.

    Полный опрос обязателен: иначе LSB других клавиш останется старым.
    Microsoft документирует и false negatives — гарантии датчик не даёт.
    """
    active = False
    try:
        get_async = ctypes.windll.user32.GetAsyncKeyState
        for vk in range(0x08, 0xFF):  # 0x01–0x06 — кнопки мыши, не клавиатура
            if get_async(vk) & 0x1:
                active = True
    except (AttributeError, OSError):
        return None
    return active


def log_path():
    """Лог хоткеев в %TEMP%: без прав администратора, portable и installed одинаково."""
    return Path(os.environ.get("TEMP", ".")) / HOOK_LOG_NAME


def log_event(message):
    """Строка диагностики хоткеев: реальное время + текст; ошибки записи не мешают.

    Лог живёт годами — при переполнении предыдущий файл уезжает в `.1`
    (держки два файла по 512 КиБ, старый перезаписывается).
    """
    path = log_path()
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{message}\n"
    try:
        if path.exists() and path.stat().st_size > HOOK_LOG_MAX_BYTES:
            path.replace(path.parent / (path.name + ".1"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass  # лог — не повод падать: хоткеи важнее


def listener_thread_dead():
    """Умер ли поток-насос keyboard: хук умирает вместе с ним.

    Пока поток жив и молчит — это подозрение (watchdog_reason). Если потока
    нет вовсе (слушатель не поднят) — False: переустановка не нужна, его
    поднимет первый же hook.
    """
    listener = getattr(keyboard, "_listener", None)
    thread = getattr(listener, "listening_thread", None) if listener else None
    return thread is not None and not thread.is_alive()


def watchdog_reason(now, last_event, last_reinstall, idle_sec, keyboard_active=True):
    """Причина переустановки хуков или None — решение сторожа.

    Общий ввод говорит лишь об отсутствии простоя. Для reinstall при живом
    listening thread нужна ещё независимая клавиатурная активность.
    """
    if idle_sec >= USER_IDLE_SEC:
        return None  # пользователь не работает: молчание хука законно
    if keyboard_active is not True:
        return None  # мышь или неизвестный датчик — не доказательство снятия хука
    silence = now - last_event
    if silence <= HOOK_SILENCE_SEC:
        return None
    if last_reinstall and now - last_reinstall < REINSTALL_GAP_SEC:
        return None
    return (f"хук не видел событий {silence:.0f} с, "
            f"последний ввод в системе {idle_sec:.0f} с назад")


class HotkeyListener(QObject):
    """Слушает хоткеи глобально и испускает Qt-сигналы triggered / quiet."""

    triggered = Signal()  # захват с выделением области
    quiet = Signal()  # тихий скриншот всех экранов

    def __init__(self, parent=None):
        super().__init__(parent)
        self._events = 0              # сколько событий видел хук (heartbeat)
        self._triggers = {}           # срабатывания хоткеев по видам (для лога)
        self._last_event = _now()     # монотонная метка последнего события
        self._last_reinstall = 0.0    # когда хуки переставляли в последний раз
        self._last_log = 0.0          # когда писали строку heartbeat в лог
        self._heartbeat_hook = None   # колбэк, который принимает все события
        self._lifecycle_error = None  # старый pair не остановлен: новый запрещён
        self._pair_cleaned = False    # handlers уже сняты при остановке pair
        self._sensor_error_logged = False
        self._keyboard_baseline_pending = True
        self._keyboard_activity = None  # только предыдущий регулярный baseline
        # Таймер создаётся в том же потоке, что и слушатель (главный поток Qt):
        # проверка идёт в GUI-потоке, решает чистая функция watchdog_reason.
        self._watchdog = QTimer(self)
        self._watchdog.setInterval(WATCHDOG_INTERVAL_MS)
        self._watchdog.timeout.connect(self.check_watchdog)

    def start(self):
        self._install_all("старт")
        self._watchdog.start()
        log_event(f"сторож включён: проверка каждые {WATCHDOG_INTERVAL_MS // 1000} с, "
                  f"порог тишины {HOOK_SILENCE_SEC:.0f} с при активном пользователе, "
                  f"простой больше {USER_IDLE_SEC:.0f} с — не повод")

    def reload(self):
        """Пересоздать хуки из настроек — применение без перезапуска (v0.2)."""
        if self._pair_needs_restart() and not self._restart_listener():
            return
        self._install_all("смена настроек")

    def _install_all(self, reason):
        """Поставить хуки заново: heartbeat → захват → тихий скриншот.

        Исключение при установке одного хука не оставляет приложение без
        остальных: причина уходит в лог, повтор — через INSTALL_RETRY_SEC.
        """
        if self._lifecycle_error is not None:
            return  # сначала остановить старый pair, а не создать поверх него новый
        capture = settings.capture_hotkey()
        quiet = settings.quiet_hotkey()
        suppress_prtscr = settings.suppress_prtscr()

        self._heartbeat_hook = None
        errors = []

        def install_heartbeat():
            self._heartbeat_hook = keyboard.hook(self.heartbeat)

        plan = [("heartbeat", install_heartbeat)]
        for combo, suppress in hooks_for(capture, suppress_prtscr):
            plan.append((f"захват {combo}",
                         lambda c=combo, s=suppress: self._install(
                             c, s, self._counting("capture", self.triggered.emit))))
        for combo, suppress in quiet_hooks_for(quiet):
            plan.append((f"тихий {combo}",
                         lambda c=combo, s=suppress: self._install(
                             c, s, self._counting("quiet", self.quiet.emit))))

        pair_cleaned, self._pair_cleaned = self._pair_cleaned, False
        if not pair_cleaned:
            try:
                keyboard.unhook_all()  # старые обработчики снимаем один раз
            except Exception as exc:  # noqa: BLE001 — любое исключение библиотеки
                errors.append(f"unhook_all: {exc!r}")

        for title, install in plan:
            try:
                install()
            except Exception as exc:  # noqa: BLE001 — любое исключение библиотеки
                errors.append(f"{title}: {exc!r}")

        self._last_event = _now()  # тишину считаем от установки, а не от старта
        listener = getattr(keyboard, "_listener", None)
        log_event(f"хуки установлены ({reason}): захват={capture}, тихий={quiet}, "
                  f"перехват PrtScr={'вкл' if suppress_prtscr else 'выкл'}, "
                  f"событий={self._events}, listener={id(listener)}, "
                  f"listening={id(getattr(listener, 'listening_thread', None))}, "
                  f"processing={id(getattr(listener, 'processing_thread', None))}")
        for error in errors:
            log_event(f"ошибка установки хука — {error}; повтор через "
                      f"{INSTALL_RETRY_SEC:.0f} с")
        if errors:
            QTimer.singleShot(int(INSTALL_RETRY_SEC * 1000),
                              lambda: self._install_all("повтор после ошибки"))

    def _install(self, combo, suppress, action):
        """Своё сочетание — свой матчер, любое с PrtScr — низкоуровневый хук.

        Имя «print screen» в таблицах keyboard раскрывается ещё и в scan 55
        (NumPad-*), поэтому сочетания с PrtScr ловим своим хуком и сверяем
        scan-код с модификаторами (баг Б2.1).

        Своё сочетание ставим собственным матчером : он гасит
        только финальную клавишу, модификаторы проходят сквозь. Библиотечный
        suppress у add_hotkey не используем — он блокирует физическое нажатие
        модификаторов и досылает вставленное нажатие (разбор — отчёт).
        """
        if PRTSCR_COMBO in combo.split("+"):
            keyboard.hook(
                lambda event: self._on_prtscr_event(event, combo, action),
                suppress=suppress)
        else:
            keyboard.hook(_ComboHook(combo, action), suppress=True)

    def _on_prtscr_event(self, event, combo, action):
        """Всё пропускаем; PrtScr с модификаторами своего сочетания — запуск."""
        if event.event_type != keyboard.KEY_DOWN or not prtscr_hit(
                combo, event, keyboard.is_pressed):
            return True
        action()
        return False  # при suppress=True системный снимок не открывается

    # --- heartbeat: колбэк на каждое событие клавиатуры ---

    def heartbeat(self, event=None):
        """Минимум работы в колбэке: счётчик и метка времени.

        Колбэк живёт в потоке хука; парсинг, файлы и Qt-сигналы здесь
        недопустимы — задержка сверх LowLevelHooksTimeout заставляет Windows
        молча снять WH_KEYBOARD_LL (event не используется, параметр нужен
        для keyboard.hook).
        """
        self._events += 1
        self._last_event = _now()

    def events_seen(self):
        """Сколько событий видел хук с момента установки (для лога)."""
        return self._events

    def _counting(self, kind, emit):
        """Действие хука: счётчик срабатываний для лога плюс сигнал в главный поток.

        Колбэк приходит из потока хука — здесь только инкремент и emit;
        сигнал подключён QueuedConnection, работа идёт в GUI-потоке.
        """
        def fire():
            self._triggers[kind] = self._triggers.get(kind, 0) + 1
            emit()
        return fire

    def silence_sec(self, now=None):
        """Сколько секунд хук молчит."""
        return (now if now is not None else _now()) - self._last_event

    # --- watchdog: жив ли хук ---

    def check_watchdog(self, now=None, idle_sec=None):
        """Один тик сторожа: молчание при активном пользователе — переустановка.

        Аргументы now/idle_sec — для прежних unit-тестов. Рабочий тик без
        аргументов дополнительно читает независимый датчик клавиатуры.
        """
        explicit_clock = now is not None or idle_sec is not None
        now = _now() if now is None else now
        idle = system_idle_seconds() if idle_sec is None else idle_sec
        if self._heartbeat_hook is None:
            if self._lifecycle_error is not None:
                self._log_heartbeat(now, idle)
                return
            log_event("heartbeat не установлен — ставлю хуки заново")
            self._install_all("нет heartbeat")
            return
        if listener_thread_dead():
            # поток-насос keyboard уже умер: хук снят вместе с ним, ждать
            # 60 с тишины незачем
            self.reinstall("поток слушателя keyboard не работает")
            return

        keyboard_active = True  # прежний контракт явного unit-вызова
        sensor_error = False
        if not explicit_clock and idle >= USER_IDLE_SEC:
            # После периода неактивности бит неизвестной давности не используем.
            self._keyboard_baseline_pending = True
            self._keyboard_activity = None
        elif not explicit_clock:
            current = keyboard_activity_since_last_check()
            sensor_error = current is None
            if sensor_error:
                keyboard_active = None
                self._keyboard_baseline_pending = True
                self._keyboard_activity = None
            else:
                # Первый опрос только очищает биты; следующий уже образует окно.
                keyboard_active = None if self._keyboard_baseline_pending else current
                self._keyboard_activity = keyboard_active
                self._keyboard_baseline_pending = False
        reason = watchdog_reason(
            now, self._last_event, self._last_reinstall, idle, keyboard_active)
        if reason:
            self.reinstall(reason)
            return
        if sensor_error and not self._sensor_error_logged:
            self._sensor_error_logged = True
            log_event("датчик клавиатуры недоступен — reinstall по общему idle отключён, "
                      "восстановление мёртвого потока активно")
        self._log_heartbeat(now, idle)

    def _log_heartbeat(self, now, idle_sec):
        """Строка «хук жив» в лог не чаще раза в HEARTBEAT_LOG_SEC."""
        if now - self._last_log < HEARTBEAT_LOG_SEC:
            return
        self._last_log = now
        log_event(f"heartbeat: событий={self._events}, "
                  f"тишина={self.silence_sec(now):.0f} с, "
                  f"последний ввод в системе={idle_sec:.0f} с назад, "
                  f"сработаний: захват={self._triggers.get('capture', 0)}, "
                  f"тихий={self._triggers.get('quiet', 0)}")

    def reinstall(self, reason):
        """Переставить хуки с нуля: свежий OS-хук + обработчики."""
        self._last_reinstall = _now()
        log_event(f"переустановка хуков: {reason}")
        if self._restart_listener() is False:
            return
        self._install_all(f"watchdog: {reason}")

    @staticmethod
    def _pair_needs_restart():
        """Есть ли живой фрагмент pair, поверх которого нельзя создавать новый."""
        listener = getattr(keyboard, "_listener", None)
        if listener is None:
            return False
        listening = getattr(listener, "listening_thread", None)
        processing = getattr(listener, "processing_thread", None)
        if listening is not None and not listening.is_alive():
            return True
        if processing is not None and not processing.is_alive():
            return True
        alive = ((listening is not None and listening.is_alive())
                 or (processing is not None and processing.is_alive()))
        return not listener.listening and alive

    def _restart_listener(self):
        """Полностью остановить прежний pair до нового SetWindowsHookEx."""
        listener = getattr(keyboard, "_listener", None)
        if listener is None:
            return True
        listening = getattr(listener, "listening_thread", None)
        processing = getattr(listener, "processing_thread", None)
        if listening is None and processing is None:
            return True
        ok = self._stop_keyboard_pair()
        if ok:
            log_event(f"pair остановлен: listening={id(listening)}, processing={id(processing)}")
        return ok

    @staticmethod
    def _stop_processing_thread(listener, thread):
        """SystemExit + пробуждение queue; True только после фактического выхода."""
        if thread is None or not thread.is_alive():
            return True
        try:
            ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_ulong(thread.ident), ctypes.py_object(SystemExit))
            listener.queue.put(SystemExit)
            thread.join(timeout=1.0)
        except (AttributeError, OSError) as exc:
            log_event(f"processing {id(thread)}: ошибка остановки — {exc!r}")
            return False
        if thread.is_alive():
            log_event(f"processing {id(thread)}: не завершился за 1 с — новый pair запрещён")
            return False
        return True

    def _stop_keyboard_pair(self):
        """Снять handlers и остановить оба потока; при ошибке новый pair запрещён."""
        listener = getattr(keyboard, "_listener", None)
        if listener is None:
            return True
        listening = getattr(listener, "listening_thread", None)
        processing = getattr(listener, "processing_thread", None)
        errors = []
        try:
            listener.listening = True  # unhook_all не должен создать pair при очистке
            keyboard.unhook_all()
        except Exception as exc:  # noqa: BLE001 — любое исключение библиотеки
            errors.append(f"unhook_all: {exc!r}")
        listener.listening = False

        if listening is not None and listening.is_alive():
            try:
                self._stop_listener_thread(listening)
            except Exception as exc:  # noqa: BLE001 — ошибка остановки не скрывается
                errors.append(f"listening {id(listening)}: {exc!r}")
        if not self._stop_processing_thread(listener, processing):
            errors.append(f"processing {id(processing)}: не остановлен")

        listening_alive = listening is not None and listening.is_alive()
        processing_alive = processing is not None and processing.is_alive()
        if listening_alive:
            errors.append(f"listening {id(listening)}: не остановлен")
        if processing_alive:
            errors.append(f"processing {id(processing)}: остался жив")
        listener.listening = listening_alive
        if errors or listening_alive or processing_alive:
            error = "; ".join(errors) or "старое состояние pair не остановлено"
            if error != self._lifecycle_error:
                log_event(f"ошибка жизненного цикла keyboard: {error}")
            self._lifecycle_error = error
            return False
        self._lifecycle_error = None
        self._pair_cleaned = True
        return True

    @staticmethod
    def _stop_listener_thread(thread):
        """Остановить поток-насос keyboard и дождаться его выхода.

        Штатный сигнал — SystemExit в поток (PyThreadState_SetAsyncExc) плюс
        WM_NULL, чтобы разбудить GetMessage: поток умирает на ближайшей
        инструкции, и Windows снимает хук вместе с потоком. Штатный для
        keyboard WM_QUIT оставлен запасным: в 0.13.5 цикл написан наоборот
        (while not GetMessage), поэтому на WM_QUIT тело цикла вызывается
        с нулевым указателем и поток падает AV-исключением — хук при этом
        снимается, но в лог попадает трейсбек, поэтому это только фолбэк.
        """
        user32 = ctypes.windll.user32
        try:
            ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_ulong(thread.ident), ctypes.py_object(SystemExit))
            user32.PostThreadMessageW(thread.native_id, WM_NULL, 0, 0)
        except (AttributeError, OSError):
            pass  # ниже подстрахует WM_QUIT
        thread.join(timeout=1.0)
        if thread.is_alive():
            try:
                user32.PostThreadMessageW(thread.native_id, WM_QUIT, 0, 0)
            except (AttributeError, OSError):
                pass
            thread.join(timeout=1.0)

    def stop(self):
        self._watchdog.stop()
        self._stop_keyboard_pair()
        log_event("хуки сняты (выход)")


_listener = None


def get_listener():
    """Единый слушатель процесса: настройки из попапов пересоздают его хуки."""
    global _listener
    if _listener is None:
        _listener = HotkeyListener()
    return _listener
