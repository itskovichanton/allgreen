# alerts

Accepts alert posts and delivers them to Telegram. Redis remembers a message key so a later post with the same key edits the existing message, and `ttl_sec` deletes it later.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

## Run

```bash
cp config.template.yml config.yml
python main.py
```

Default port is **8084**. With an empty `telegram.token` the process starts and ignores sends. Save the token in Settings. The group and its topics are claimed from the web and from the forum, as described in the repository README. A topic is used only when its title equals a category code exactly.

## HTTP

`POST /telegram/post` with a JSON body:

```json
{"alert": {"message": "disk 90%", "subject": "web-1", "level": 1, "thread": "ops", "key": "disk:web-1", "ttl_sec": 600}}
```
