# Сборка установщика LogaShot v0.5.2

Скрипт `setup.iss` собран. На этой машине установлен **Inno Setup 7** (`C:\Program Files\Inno Setup 7\ISCC.exe`), установщик уже скомпилирован автоматически.

## Требования

- Windows 10 1809 или новее (`MinVersion=10.0.17763` в `setup.iss`: Python 3.14-рантайм не работает на Win7/8)
- Inno Setup 6.x/7.x
- Уже собранная portable-сборка: `04_KimiCode/v0.1/dist/LogaShot/`

## Как собрать установщик

1. Убедиться, что `dist/LogaShot/` содержит актуальную portable-сборку (без `settings.ini` — иначе установленная копия пропустит тост первого запуска).
2. Запустить компилятор с **абсолютным путём** к скрипту (в некоторых окружениях относительный путь к скрипту в папке с кириллицей не находит исходные файлы):

   ```cmd
   "C:\Program Files\Inno Setup 7\ISCC.exe" "C:\...\04_KimiCode\v0.1\scripts\setup.iss"
   ```

3. Артефакт появится в `04_KimiCode/v0.1/dist/LogaShot_0.5.2_setup.exe`.

## Бесшумная установка

```cmd
LogaShot_0.5.2_setup.exe /VERYSILENT /NORESTART
```

## Что делает установщик

- Копирует `dist/LogaShot/` в `{Program Files}\LogaShot`.
- Удаляет файл `portable` из папки установки, чтобы приложение использовало QSettings через реестр/профиль пользователя.
- Создаёт ярлык в меню «Пуск» и опционально на рабочем столе.
- Поддерживает стандартную деинсталляцию.

## Portable-версия

Папка `dist/LogaShot/` уже является portable-версией: рядом с `LogaShot.exe` лежит файл `portable`, и QSettings пишет `settings.ini` в эту же папку.
