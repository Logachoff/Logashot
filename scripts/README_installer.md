# Сборка установщика LogaShot v0.10.0

Установщик использует ту же папку приложения, что и portable-версия. Команды ниже выполняйте из корня репозитория.

## Требования

- Windows 10 1809 или новее (`MinVersion=10.0.17763` в `setup.iss`: Python 3.14-рантайм не работает на Win7/8)
- Inno Setup 6.x/7.x
- Уже собранная portable-сборка: `dist/LogaShot/`

## Как собрать установщик

1. Выполните `python dev\build.py` и проверьте содержимое `dist/LogaShot/`. Скрипт установки исключает `portable` и `settings.ini`.
2. Запустите компилятор с полным путём к скрипту.

   ```cmd
   "C:\Program Files\Inno Setup 7\ISCC.exe" "%CD%\scripts\setup.iss"
   ```

3. Артефакт появится в `dist/LogaShot_0.10.0_setup.exe`.

## Бесшумная установка

```cmd
LogaShot_0.10.0_setup.exe /VERYSILENT /NORESTART
```

## Что делает установщик

- Копирует `dist/LogaShot/` в `{Program Files}\LogaShot`.
- Удаляет файл `portable` из папки установки, чтобы приложение использовало QSettings через реестр/профиль пользователя.
- Создаёт ярлык в меню «Пуск» и опционально на рабочем столе.
- Поддерживает стандартную деинсталляцию.

## Portable-версия

Папка `dist/LogaShot/` уже является portable-версией: рядом с `LogaShot.exe` лежит файл `portable`, и QSettings пишет `settings.ini` в эту же папку.
