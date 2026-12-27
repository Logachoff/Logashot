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
    "\nShift — шаг 45°": "\nShift — 45° increments",
    "\nShift — квадрат": "\nShift — square",
    "\nКолесо — изменить · Двойной клик по кнопке — сбросить": "\nScroll to adjust · Double-click the button to reset",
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
    "Горячая клавиша: {label}. Если не срабатывает — проверьте конфликт "
    "с другими программами":
        "Hotkey: {label}. If it doesn't work, check for a conflict with other apps",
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

    # --- firstrun ---
    "Первый снимок": "Your first screenshot",
    "Эта подсказка появится один раз.": "You'll only see this tip once.",
    "Запуск": "Start",
    "Область": "Selection",
    "Результат": "Result",
    "Нажмите {combo} или щёлкните значок LogaShot возле часов. "
    "Скрытые значки — под стрелкой вверх.":
        "Press {combo} or click the LogaShot icon by the clock. "
        "Click the up arrow to see hidden icons.",
    "Щёлкните по окну или выделите область мышью.":
        "Click a window or drag to select an area.",
    "Нажмите «Копировать» для вставки в чат или «Сохранить как…» для записи в файл.":
        "Click Copy to paste into a chat, or Save as… to create a file.",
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
    "Пин — оставить скрин <b>поверх окон</b>: переписывайте из 1С в Excel, "
    "не переключаясь":
        "Pin — keep the shot <b>on top of windows</b>: retype from 1C into "
        "Excel without switching",

    # --- panel ---
    "Скопировать в буфер — Ctrl+C": "Copy to clipboard — Ctrl+C",
    "Сохранить как… · Ctrl+S": "Save as… · Ctrl+S",
    "Выбор · V\nПеремещайте и редактируйте объекты.": "Select · V\nMove and edit objects.",
    "Стрелка · 1\nНажмите и потяните мышью.": "Arrow · 1\nPress and drag.",
    "Текст · 2\nЩёлкните и введите текст.": "Text · 2\nClick and type.",
    "Мозаика · 3\nВыделите область, которую нужно скрыть.": "Mosaic · 3\nSelect the area to hide.",
    "Маркер · 6\nОбведите нужный фрагмент.": "Marker · 6\nDraw around the area.",
    "Заливка · 7\nВыделите область цветом.": "Highlight · 7\nHighlight an area with color.",
    "Прожектор · Alt+7\nВыделите одну или несколько светлых областей.": "Spotlight · Alt+7\nSelect one or more areas to keep bright.",
    "Рамка · 8\nОбведите область прямоугольником.": "Frame · 8\nDraw a rectangle around an area.",
    "OCR · 5\nВыделите текст для копирования в буфер.\nРаспознавание работает локально, без облака.": "OCR · 5\nSelect text to copy to the clipboard.\nRecognition runs locally, without cloud services.",
    "Номер шага · 4\nЩёлкните, чтобы поставить номер.": "Step number · 4\nClick to add a number.",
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
    "Исходный": "Original",
    "Для переписки": "For messaging",
    "Для чатов": "For chats",
    "Красный — ошибка": "Red — error",
    "Оранжевый — обрати внимание": "Orange — pay attention",
    "Зелёный — всё в порядке": "Green — all good",
    "Тёмный — контрастный": "Dark — high contrast",
    "Белый — для тёмного фона": "White — for dark backgrounds",
    "Синий — нейтрально": "Blue — neutral",
    "Цвет объекта": "Object color",
    "Нажмите и введите новое сочетание": "Click, then press a new combination",
    "Жду нажатия…": "Waiting for keys…",
    "Сразу": "Always",
    "По Ctrl": "Hold Ctrl",
    "Панель": "Toolbar",
    "НАСТРОЙКИ": "SETTINGS",
    "Визитка на снимке": "Signature on screenshot",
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
    "Занято тихим скриншотом — выберите другое":
        "Taken by the silent screenshot — choose another",
    "Занято захватом — выберите другое сочетание":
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
# Регистрируем строку из условной ветки в pin.py.
CONDITIONAL_MESSAGES = {
    "pin": ("Восстановить",),
}
