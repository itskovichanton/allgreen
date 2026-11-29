# Запуск приложения как systemd-сервиса

## 1. Сборка на сервере

На машине, где будет работать сервис:

```bash
cd /var/www/checklist-app   # или ваш путь к проекту
npm ci
npm run build
```

Убедитесь, что в проекте есть папка `.output` и файл `.output/server/index.mjs`.

## 2. Установка unit-файла

Скопируйте unit-файл в systemd:

```bash
sudo cp deploy/nuxt-checklist.service /usr/lib/systemd/system/
```

Отредактируйте при необходимости:

- **User/Group** — пользователь, от которого запускается приложение (например `www-data`, или создайте отдельного `checklist`).
- **WorkingDirectory** — полный путь к каталогу проекта (должен совпадать с тем, где вы делали `npm run build`).
- **PORT** — порт приложения (по умолчанию 3000).
- **SERVER_URL** — базовый URL бэкенда API (откуда загружаются проекты). Например `http://localhost:8081` или `http://backend-server:8081`. Эндпоинт `/checklistapp/get_items` дописывается автоматически.

## 3. Запуск и автозагрузка

```bash
sudo systemctl daemon-reload
sudo systemctl enable nuxt-checklist   # автозапуск при загрузке системы
sudo systemctl start nuxt-checklist
sudo systemctl status nuxt-checklist
```

## 4. Полезные команды

```bash
# Логи
sudo journalctl -u nuxt-checklist -f

# Перезапуск после обновления кода
cd /var/www/checklist-app && npm ci && npm run build
sudo systemctl restart nuxt-checklist
```

## 5. Проксирование через Nginx (опционально)

Если приложение должно быть на порту 80/443, настройте Nginx как reverse proxy:

```nginx
server {
    listen 80;
    server_name your-domain.example;
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
    }
}
```

После изменения конфига: `sudo nginx -t && sudo systemctl reload nginx`.
