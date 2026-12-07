# XELLA SHOP — запуск Telegram Stars

Платежи отключены по умолчанию. Для реальных платежей нужен постоянно работающий HTTPS сервер и постоянное хранилище SQLite (не GitHub Pages).

## Развёртывание
1. Создать Python web service на Render (или VPS), подключить этот репозиторий.
2. Start command: python backend/server.py. Build command: python -m py_compile backend/server.py.
3. Включить постоянный диск, установить DATABASE_PATH на путь на диске; бесплатный временный диск годится только для теста.
4. В настройках сервера, не в GitHub, задать BOT_TOKEN (новый токен после ротации через BotFather), WEBHOOK_SECRET (случайная строка), ADMIN_IDS (Telegram ID владельца), CATALOG_JSON (реальные ID и цены в целых Stars). PAYMENTS_ENABLED=0.
5. Зарегистрировать HTTPS webhook через Telegram setWebhook с secret_token, allowed_updates message и pre_checkout_query. Не передавать токен в браузере или исходниках.
6. Проверить авторизацию и тестовые платежи в тестовом окружении Telegram. Согласовать цены, условия продажи, выдачу и возвраты. Привязать HTTPS API к PAYMENT_API в index.html. До этого кнопку не активировать.
7. Только после тестирования и согласования установить PAYMENTS_ENABLED=1.

Stars не эквивалентны рублям 1:1. Не принимать реальные платежи за демонстрационные позиции. Сервер не осуществляет автоматическую выдачу товара или возвраты; эти процессы нужно реализовать перед запуском.
