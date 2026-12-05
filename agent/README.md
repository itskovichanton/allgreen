# Агент Allgreen

Агент ставится на Linux-машину, где будут работать сервисы. Платформу (Docker Compose, Postgres, web) на эту машину ставить не нужно. macOS не поддерживается: нужен systemd.

Агент — это [shell2http](https://github.com/msoap/shell2http) и набор скриптов. Control plane ходит на него по HTTP с логином `agent`. Он видит только systemd-юниты и контейнеры, чьи имена начинаются с `allgreen__`.

Автор: [Anton Itskovich](https://github.com/itskovichanton/)

## Скачать и запустить

На целевой машине, из-под root. Пароль — тот же `ALLGREEN_PASSWORD`, что в `.env` на машине с платформой (обычно `/root/allgreen/.env`). Новый пароль придумывать нельзя: serviceapi подписывается им, и чужой пароль даёт 401 на каждый запрос.

Пока этот установщик есть в ветке `release_0.0.1`:

```bash
sudo ALLGREEN_PASSWORD='пароль-с-control-plane' ALLGREEN_AGENT_REF=release_0.0.1 \
  bash -c "$(curl -fsSL https://raw.githubusercontent.com/itskovichanton/allgreen/release_0.0.1/agent/install-agent.sh)"
```

Когда файл попадёт в `master`, ветку можно убрать:

```bash
sudo ALLGREEN_PASSWORD='пароль-с-control-plane' \
  bash -c "$(curl -fsSL https://raw.githubusercontent.com/itskovichanton/allgreen/master/agent/install-agent.sh)"
```

`bash -c "$(curl …)"` нужен, чтобы вопросы установщика читались с клавиатуры. `curl | sh` так не умеет: stdin занят самим скриптом.

Что скачивается:

1. Сам `install-agent.sh` — короткий загрузчик.
2. Архив агента с последнего GitHub Release (`allgreen-agent.tar.gz`), с проверкой SHA-256. В архиве только `install.sh`, `start.sh` и `scripts/`, не весь репозиторий.
3. Если такого релиза ещё нет, загрузчик забирает из git только каталог `agent/` (`git clone --filter=blob:none --sparse`). Для этого на машине нужен git. В этом случае `ALLGREEN_AGENT_REF` должен совпадать с веткой в URL.

Дальше загрузчик запускает `install.sh`. Ниже его шаги. Enter принимает значение в скобках. Файлы пишутся только после подтверждения в конце.

## Шаги установщика

1. **Проверка машины.** Нужен root и systemd. Без systemd установщик останавливается.

2. **shell2http.** Если бинарника нет в `PATH`, скачивается последний релиз под CPU этой машины (`amd64`, `arm64`, `armv6`, `386`) в `/usr/local/bin`. Сначала сверяется SHA-256. Для скачивания нужен `curl` и выход в GitHub. `curl` ставится через apt, dnf или yum, если его нет и такой пакетный менеджер есть. `python3` ставится так же: без него агент поднимется, но разбор логов работать не будет.

3. **Каталог.** Куда копировать скрипты. По умолчанию `/opt/allgreen-agent`.

4. **Порт.** HTTP-порт, на который ходит control plane. По умолчанию `4001`. Если порт занят, установщик говорит об этом и просит другой. Другой порт потом нужно записать в каталог машин (шаг после установки).

5. **Пароль control plane.** Логин всегда `agent`. Пароль берётся из переменной `ALLGREEN_PASSWORD`. Если её не передали, установщик ищет `/root/allgreen/.env` и `/opt/allgreen/.env` — на отдельной машине этих файлов нет, поэтому пароль спрашивается в терминале. Пустой пароль прерывает установку, ничего не записав.

6. **Подтверждение.** Показывает каталог, порт и логин. `n` отменяет установку, ничего не записав. Любой другой ответ, включая Enter, продолжает.

7. **Запись и запуск.** Копирует `start.sh` и `scripts/`, пишет `/etc/allgreen/agent.env` с правами 600 (только root), ставит unit `allgreen-agent` и запускает его. Unit работает от root: скрипты перезапускают юниты и контейнеры и читают чужие порты.

В конце печатается `systemctl status allgreen-agent` и SQL для базы `allgreen`. Порт 4001 уже стоит по умолчанию, этот SQL нужен, если порт другой или строку машины удобнее завести прямо в базе.

## После установки

Control plane должен открывать `http://<ip этой машины>:4001`. Порт откройте только для машины с платформой.

В веб-интерфейсе: **Settings → Machines**, новая машина. IP — тот, с которого платформа достучится до агента. Environment `prod`, если машину надо проверять. Agent port — `4001` или тот, что выбрали на шаге 4. Пароль агента оставьте пустым: подставится общий пароль control plane.

Проверка на самой машине:

```bash
systemctl status allgreen-agent
```

Сменить порт позже: править `ALLGREEN_AGENT_PORT` в `/etc/allgreen/agent.env`, затем `systemctl restart allgreen-agent`, и то же число записать в Agent port этой машины в Settings.

## Собрать архив для релиза

С машины, где есть этот репозиторий:

```bash
./agent/pack.sh
```

Появятся `dist/agent/allgreen-agent.tar.gz` и `dist/agent/checksums.txt`. Их и `agent/install-agent.sh` нужно приложить к GitHub Release. После этого целевая машина качает архив, а не каталог из git.
