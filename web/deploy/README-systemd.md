# Running the app as a systemd service

## 1. Build on the server

On the machine where the service will run:

```bash
cd /var/www/checklist-app   # or your project path
npm ci
npm run build
```

Make sure the project has a `.output` folder and `.output/server/index.mjs`.

## 2. Install the unit file

Copy the unit file into systemd:

```bash
sudo cp deploy/nuxt-checklist.service /usr/lib/systemd/system/
```

Edit if needed:

- **User/Group** — user the app runs as (e.g. `www-data`, or create a dedicated `checklist` user).
- **WorkingDirectory** — full path to the project directory (same place you ran `npm run build`).
- **PORT** — application port (default 3000).
- **SERVER_URL** — base URL of the API backend (where projects are loaded from). For example `http://localhost:8081` or `http://backend-server:8081`. The `/checklistapp/get_items` endpoint is appended automatically.

## 3. Start and enable on boot

```bash
sudo systemctl daemon-reload
sudo systemctl enable nuxt-checklist   # start on system boot
sudo systemctl start nuxt-checklist
sudo systemctl status nuxt-checklist
```

## 4. Useful commands

```bash
# Logs
sudo journalctl -u nuxt-checklist -f

# Restart after code update
cd /var/www/checklist-app && npm ci && npm run build
sudo systemctl restart nuxt-checklist
```

## 5. Nginx reverse proxy (optional)

If the app should be on port 80/443, configure Nginx as a reverse proxy:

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

After changing the config: `sudo nginx -t && sudo systemctl reload nginx`.