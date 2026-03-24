# DEPLOY_VPS.md

Ниже — подробный production-гайд по развёртыванию текущего hardcoded RISE ticket bot на Linux VPS.

Важно:

- этот бот уже заточен под один сервер
- все production role/channel IDs уже прописаны в коде
- при обычном запуске чаще всего вручную нужно проверить именно нумерацию тикетов

Главный файл с константами:

`bot/core/rise_constants.py`

## 1. Создать бота в Discord Developer Portal

1. Откройте [Discord Developer Portal](https://discord.com/developers/applications)
2. Нажмите `New Application`
3. Задайте имя приложения
4. Откройте раздел `Bot`
5. Нажмите `Add Bot`

## 2. Включить нужные intents

В разделе `Bot` включите:

- `SERVER MEMBERS INTENT`
- `MESSAGE CONTENT INTENT`

Этого требует текущая реализация, потому что бот:

- работает с участниками
- отслеживает сообщения тикетов для транскриптов
- использует runtime message handling

## 3. Получить токен

В разделе `Bot`:

1. нажмите `Reset Token` или `Copy`
2. сохраните токен
3. позже вставьте его в `.env`

Никогда не коммитьте токен в GitHub.

## 4. Какие права нужны боту

Приглашённому боту нужны как минимум такие права:

- View Channels
- Send Messages
- Send Messages in Threads
- Read Message History
- Embed Links
- Attach Files
- Use External Emojis
- Manage Channels
- Manage Messages
- Manage Roles / Manage Permissions
- Mention Everyone
- Add Reactions
- Use Slash Commands

Почему это нужно текущему runtime:

- `Send Messages`, `Embed Links`, `Attach Files` — отправка стартовых сообщений, embeds и транскриптов
- `Read Message History` — сбор транскриптов
- `Manage Channels` — переименование и удаление каналов тикетов
- `Manage Roles / Manage Permissions` — выставление permission overwrites
- `Manage Messages` — очистка lifecycle UI сообщений
- `Use Slash Commands` — runtime moderation commands

## 5. Сгенерировать invite link

Откройте:

- `OAuth2`
- `URL Generator`

Выберите:

- `bot`
- `applications.commands`

Поставьте права из списка выше и откройте сгенерированную ссылку.

Пригласите бота на сервер RISE.

## 6. Подготовить VPS

Предполагается, что у вас уже есть доступ к VPS по SSH.

Пример:

```bash
ssh root@YOUR_SERVER_IP
```

или:

```bash
ssh deploy@YOUR_SERVER_IP
```

## 7. Установить Python и базовые пакеты

Для Ubuntu / Debian:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git
```

Проверка:

```bash
python3 --version
```

Рекомендуется Python 3.11+.

## 8. Залить проект на GitHub

На локальной машине:

```bash
git init
git add .
git commit -m "Release prep"
git branch -M main
git remote add origin git@github.com:YOUR_ACCOUNT/RISE-ticket-bot.git
git push -u origin main
```

Убедитесь, что в репозиторий не попадают:

- `.env`
- `tickets.db`
- `__pycache__/`
- `.pytest_cache/`

## 9. Клонировать проект на VPS

На VPS:

```bash
sudo mkdir -p /opt/rise-ticket-bot
sudo chown "$USER":"$USER" /opt/rise-ticket-bot
cd /opt/rise-ticket-bot
git clone https://github.com/YOUR_ACCOUNT/RISE-ticket-bot.git .
```

## 10. Создать виртуальное окружение

```bash
python3 -m venv .venv
source .venv/bin/activate
```

## 11. Установить зависимости

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

## 12. Создать `.env`

```bash
cp .env.example .env
nano .env
```

Минимальное содержимое:

```env
DISCORD_TOKEN=your_real_bot_token
DATABASE_URL=sqlite:///./tickets.db
```

Что важно:

- `DISCORD_TOKEN` обязателен
- `DATABASE_URL` можно оставить таким, как в примере
- текущий бот нормально работает с SQLite в формате:
  - `sqlite:///./tickets.db`

Если `DATABASE_URL` не задан, bootstrap всё равно возьмёт дефолтный путь `sqlite:///./tickets.db`, но лучше хранить его явно в `.env`.

## 13. Проверить и при необходимости поправить нумерацию

Это самый важный шаг при миграции.

Все role/channel IDs уже прописаны в коде.

Главное, что нужно проверить вручную перед первым production-запуском:

- стартовые номера тикетов

Где они лежат:

- `bot/core/rise_constants.py`
- `TICKET_SPECS`
- поле `counter_start` у каждого типа тикета

Если вы переходите со старого бота, нужно выставить значения так, чтобы новый бот продолжил уже живую последовательность.

Иначе новые тикеты могут получить номера, которые начнутся заново.

## 14. Сделать scripts исполняемыми

```bash
chmod +x start.sh
chmod +x stop.sh
chmod +x restart.sh
```

## 15. Как работают scripts

### `./start.sh`

- подгружает `.env`, если он существует
- активирует `.venv` или `venv`, если они есть
- подставляет дефолтный `DATABASE_URL`, если переменная не задана
- по умолчанию запускает бота в фоне и пишет PID в `.bot.pid`
- лог пишет в `bot.log`

Для foreground-режима:

```bash
./start.sh --foreground
```

### `./stop.sh`

- пытается остановить процесс по `.bot.pid`
- если PID-файл неактуален, делает fallback через поиск процесса bootstrap

### `./restart.sh`

- останавливает бота
- затем запускает заново

## 16. Первый ручной запуск

```bash
./start.sh
```

Проверка:

```bash
tail -f bot.log
```

Остановить:

```bash
./stop.sh
```

Перезапустить:

```bash
./restart.sh
```

## 17. systemd автозапуск

Создайте unit:

```bash
sudo nano /etc/systemd/system/rise-ticket-bot.service
```

Пример:

```ini
[Unit]
Description=RISE Ticket Bot
After=network.target

[Service]
Type=simple
User=deploy
WorkingDirectory=/opt/rise-ticket-bot
ExecStart=/bin/bash /opt/rise-ticket-bot/start.sh --foreground
ExecStop=/bin/bash /opt/rise-ticket-bot/stop.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Дальше:

```bash
sudo systemctl daemon-reload
sudo systemctl enable rise-ticket-bot
sudo systemctl start rise-ticket-bot
sudo systemctl status rise-ticket-bot
```

Логи:

```bash
journalctl -u rise-ticket-bot -f
```

## 18. Как обновлять бота

```bash
cd /opt/rise-ticket-bot
git pull
source .venv/bin/activate
pip install -r requirements.txt
./restart.sh
```

Если используете systemd:

```bash
sudo systemctl restart rise-ticket-bot
```

## 19. Где менять production IDs

Все production IDs уже централизованы в:

`bot/core/rise_constants.py`

Там находятся:

- ID сервера
- ID панели
- ID категории тикетов
- transcript routing IDs
- ping roles
- access roles
- numbering starts

Новые raw IDs не нужно искать по разным файлам.

## 20. Что обычно нужно менять вручную после деплоя

Обычно после деплоя проверяют:

- корректный `DISCORD_TOKEN` в `.env`
- что бот приглашён на нужный сервер
- что ему выданы нужные права
- что стартовые номера тикетов продолжают старую live-нумерацию

Во всех остальных случаях основная production-конфигурация уже лежит в коде.
