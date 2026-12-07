#!/bin/sh

cd "$(dirname "$0")" || exit 1

if [ -x .venv/bin/python ]; then
    .venv/bin/python main.py
    status=$?
else
    printf '%s\n' 'Перед первым запуском настрой Python по разделу «Запуск на Mac» в README.md.'
    status=1
fi

if [ "$status" -ne 0 ] && [ -t 0 ]; then
    printf '%s' 'Нажми Enter, чтобы закрыть окно. '
    read -r answer
fi
exit "$status"
