"""Английские переводы UI-строк LogaShot (эталон — русский исходник в коде).

Ключ — исходная строка ровно как в коде (вместе с плейсхолдерами {name}),
значение — английский текст. Одна строка может встречаться в нескольких
контекстах (например «Настройки» — панель и трей): перевод один, поэтому
словарь плоский.

Правится этот файл, а `dev/i18n_update.py` пересобирает.ts/.qm.
Вычитку en делает проверяющий перед приёмкой.
"""

TRANSLATIONS = {
    "Копировать": "Copy",
    "Уменьшить · колесо вниз": "Decrease · Scroll down",
    "Увеличить · колесо вверх": "Increase · Scroll up",
    "Авто": "Auto",
    "Прожектор · Alt+7": "Spotlight · Alt+7",
    " · Shift — шаг 45°": " · Shift — 45° increments",
    " · Shift — квадрат": " · Shift — square",
    " · Колесо — изменить · Двойной клик по кнопке — сбросить": " · Scroll to adjust · Double-click the button to reset",
    " · Удерживайте пробел для просмотра": " · Hold Space to preview",
    "В буфере всегда {w} × {h}": "Clipboard always {w} × {h}",
    "Захват": "Capture",
    "Сохранение": "Saving",
    "Приложение": "Application",
    # --- about ---
    "Проверить обновления": "Check for updates",
    "Проверяю…": "Checking…",
    "Проверено {moment} · на GitHub: v{version} · у вас актуальная":
        "Checked {moment} · on GitHub: v{version} · you have the latest",
    "Доступна v{version} · проверено {moment}":
        "v{version} is available · checked {moment}",
    "Проверка не удалась · {moment}": "Check failed · {moment}",
    "Не удалось проверить — нет связи или GitHub недоступен":
        "Couldn't check — no connection or GitHub is unreachable",
    "Скачать": "Download",
    "О программе": "About",
    "Закрыть": "Close",
    "версия {version}": "version {version}",
    "Автор: {author}": "Author: {author}",
    "Открытое ПО": "Open source",
    "лицензия MIT": "MIT license",
    "Открыть текст лицензии": "Open the license text",

    # --- canvas ---
    "Текст аннотации": "Annotation text",
    "OCR недоступен: {reason}": "OCR unavailable: {reason}",
    "Горячая клавиша: {label}. Если не срабатывает — проверь конфликт "
    "с другими программами":
        "Hotkey: {label}. If it doesn't work, check for a conflict with other apps",
    "PrtScr перехвачен — стандартный снимок Windows открываться не будет":
        "PrtScr is captured — the standard Windows screenshot won't open",
    "PrtScr у Windows — стандартный снимок остаётся за системой":
        "PrtScr belongs to Windows again — the standard screenshot is the system's",
    "Сохранено в Рисунки · Скопировано": "Saved to Pictures · Copied",
    "Файл не сохранился, но кадр в буфере":
        "The file wasn't saved, but the shot is in the clipboard",
    "Скопировано в буфер": "Copied to the clipboard",
    "Сохранить скриншот": "Save screenshot",
    "Файл не сохранился — проверьте доступ к папке":
        "The file wasn't saved — check access to the folder",
    "Скриншот сохранён — открываю папку": "Screenshot saved — opening the folder",
    "Сохранён в {folder}, но папку не открыл":
        "Saved to {folder}, but the folder didn't open",
    "Не удалось открыть папку — {reason}": "Couldn't open the folder — {reason}",
    "Открываю папку со скриншотами": "Opening the screenshots folder",
    "Файл не сохранился — проверьте доступ к диску":
        "The file wasn't saved — check access to the disk",
    "Не нашли почтовый клиент — кадр уже в буфере":
        "No mail client found — the shot is in the clipboard",
    "Письмо открыто в почте": "The email is open in your mail app",
    "Сначала сохраните — Enter": "Save it first — Enter",
    "Файл не найден — сохраните заново": "The file is missing — save it again",
    "Не удалось открыть файл — {reason}": "Couldn't open the file — {reason}",
    "Открываю файл": "Opening the file",
    "Водяной знак включён": "Watermark enabled",
    "Водяной знак выключен": "Watermark disabled",

    # --- firstrun ---
    "LogaShot — как это работает": "LogaShot — how it works",
    "Покажу один раз. Дальше — просто работает.":
        "Shown once. After that it just works.",
    "Нажми и выдели область. Скриншот сразу сохраняется в «Рисунки/LogaShot» "
    "и копируется в буфер.":
        "Press and drag over an area. The screenshot goes to “Pictures/LogaShot” "
        "and to the clipboard right away.",
    "Кадр в буфер — отправляй куда привык. В почту — Ctrl+M.":
        "The shot is in the clipboard — send it wherever you like. "
        "To email — Ctrl+M.",
    "Пин": "Pin",
    "Закрепит скрин поверх окон — переписывай из 1С в Excel, не переключаясь.":
        "Pins the shot on top of windows — retype from 1C into Excel "
        "without switching.",
    "Маркер": "Marker",
    "Обведи текст, замажь лишнее, подсвети главное — как в Paint, только быстрее.":
        "Circle the text, blur the extra, highlight the key point — "
        "like Paint, only faster.",
    "Логика понятна )": "Got it )",

    # --- mailer ---
    "Скриншот LogaShot": "LogaShot screenshot",

    # --- main ---
    "LogaShot уже работает — иконка в трее":
        "LogaShot is already running — the icon is in the tray",
    "LogaShot запущен · живёт в трее · {combo} — снять скриншот":
        "LogaShot is running · lives in the tray · {combo} — take a screenshot",
    "Скриншот не создан — попробуйте ещё раз":
        "Screenshot wasn't created — try again",

    # --- ocr ---
    "Текст не распознан": "No text recognized",
    "Текст скопирован · {count} символов": "Text copied · {count} characters",
    "Windows.Media.Ocr недоступен: {reason}":
        "Windows.Media.Ocr unavailable: {reason}",
    "нет языковых пакетов распознавания": "no OCR language packs installed",

    # --- overlay ---
    "Пин — оставить скрин <b>поверх окон</b>: переписывай из 1С в Excel, "
    "не переключаясь":
        "Pin — keep the shot <b>on top of windows</b>: retype from 1C into "
        "Excel without switching",

    # --- panel ---
    "Скопировать в буфер — Ctrl+C": "Copy to clipboard — Ctrl+C",
    "Сохранить копию в папку — Ctrl+S": "Save a copy to the folder — Ctrl+S",
    "Выбор — двигать и править объекты · клавиша V":
        "Select — move and edit objects · key V",
    "Стрелка — нажми и потяни · клавиша 1": "Arrow — press and drag · key 1",
    "Текст — клик и печатай · клавиша 2": "Text — click and type · key 2",
    "Замазать чувствительное — мозаика, не чёрный квадрат · клавиша 3":
        "Blur sensitive data — mosaic, not a black box · key 3",
    "Маркер — обведи, как в Paint · клавиша 6":
        "Marker — circle it like in Paint · key 6",
    "Выделение области — подсвети текстовый кусок · клавиша 7":
        "Highlight — light up a piece of text · key 7",
    "Рамка — обведи прямоугольником, цвет как у аннотаций · клавиша 8":
        "Frame — draw a rectangle, color as annotations · key 8",
    "OCR — выдели текст, он попадёт в буфер (локально, без облака) · клавиша 5":
        "OCR — select text, it goes to the clipboard (locally, no cloud) · key 5",
    "Номер шага — клик · клавиша 4": "Step number — click · key 4",
    "Цвет аннотаций": "Annotation color",
    "Отменить — Ctrl+Z": "Undo — Ctrl+Z",
    "Открыть папку со скриншотами — Ctrl+O": "Open the screenshots folder — Ctrl+O",
    "Открыть сохранённый файл": "Open the saved file",
    "Формат файла": "File format",
    "Выслать по почте — Ctrl+M": "Send by email — Ctrl+M",
    "Масштаб файла": "File scale",
    "Закрепить поверх окон — скриншот подождёт рядом":
        "Pin on top of windows — the shot waits nearby",
    "Настройки": "Settings",
    "Отменить — Esc": "Cancel — Esc",
    "LogaShot · О программе": "LogaShot · About",
    "Снять с пина — вернуться к захвату": "Unpin — back to capture",
    "100% — исходный": "100% — original",
    "75% — для переписки": "75% — for messaging",
    "50% — для чатов": "50% — for chats",
    "МАСШТАБ ФАЙЛА": "FILE SCALE",
    "Красный — ошибка": "Red — error",
    "Оранжевый — обрати внимание": "Orange — pay attention",
    "Зелёный — всё в порядке": "Green — all good",
    "Тёмный — контрастный": "Dark — high contrast",
    "Белый — для тёмного фона": "White — for dark backgrounds",
    "Синий — нейтрально": "Blue — neutral",
    "ЦВЕТ": "COLOR",
    "Цвет объекта": "Object color",
    "Нажми, затем — новое сочетание": "Click, then press a new combination",
    "Жду нажатия…": "Waiting for keys…",
    "Сразу — панель после выделения": "Immediately — panel after selection",
    "По Ctrl — пока держишь клавишу": "On Ctrl — while you hold the key",
    "НАСТРОЙКИ": "SETTINGS",
    "Полоска-визитка": "Name tag strip",
    "«Снято в LogaShot» в углу кадра — свободно отключается":
        "“Shot with LogaShot” in the corner — can be turned off",
    "Горячая клавиша": "Hotkey",
    "Тихий скриншот всех экранов": "Silent screenshot of all screens",
    "Перехватывать PrtScr у Windows": "Capture PrtScr from Windows",
    "Когда включено, стандартный снимок Windows не откроется":
        "When on, the standard Windows screenshot won't open",
    "Запускать вместе с Windows": "Start with Windows",
    "LogaShot будет в трее сразу после входа в Windows":
        "LogaShot will be in the tray right after you sign in",
    "Занято тихим скриншотом — выбери другое":
        "Taken by the silent screenshot — choose another",
    "Занято захватом — выбери другое сочетание":
        "Taken by capture — choose another combination",

    # --- panel: авто-выделение окна под курсором ---
    "Выделять окна под курсором": "Select windows under the cursor",
    "Клик по окну берёт его целиком, перетаскивание — ручное выделение":
        "Click a window to capture it whole; drag to select manually",

    # --- pin ---
    "Свернуть": "Minimize",
    "Развернуть во весь экран": "Maximize",
    "Восстановить": "Restore",
    # «Закрыть» уже есть в about

    # --- quiet ---
    "экран": "screen",
    "экрана": "screens",
    "экранов": "screens",
    "Сохранено": "Saved",
    "Сохранено: {count} {word}": "Saved: {count} {word}",

    # --- tray ---
    "Снять скриншот": "Take a screenshot",
    "Сохранить все экраны": "Save all screens",
    "Доступна версия {version}": "Version {version} available",
    "У вас актуальная версия (v{version})":
        "You have the latest version (v{version})",
    "Выход": "Quit",
}


# lupdate не извлекает отдельные ветки условного выражения внутри translate.
# Рантайм-строки остаются в canvas/pin; здесь регистрируются только их контексты.
CONDITIONAL_MESSAGES = {
    "canvas": ("Водяной знак включён", "Водяной знак выключен"),
    "pin": ("Восстановить",),
}
