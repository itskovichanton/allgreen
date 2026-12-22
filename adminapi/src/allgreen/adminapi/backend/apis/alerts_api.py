import base64
from typing import Protocol

import requests
from src.mybootstrap_core_itskovichanton.logger import LoggerService
from src.mybootstrap_ioc_itskovichanton.ioc import bean


class AlertsApi(Protocol):

    def dm_document(self, chat_id: int, text: str, filename: str, data: bytes) -> dict:
        """{"ok": bool, "error": str}. Never raises."""
        ...


@bean(alerts_url=("alerts.url", str, "http://127.0.0.1:8084"))
class AlertsApiImpl(AlertsApi):
    logger_service: LoggerService

    def init(self, **kwargs):
        # Not the logged session: the body carries the whole PDF.
        self._session = requests.Session()
        self._logger = self.logger_service.get_file_logger("alerts-api")

    def dm_document(self, chat_id: int, text: str, filename: str, data: bytes) -> dict:
        body = {
            "chat_id": int(chat_id),
            "text": text or "",
            "filename": filename,
            "document_base64": base64.b64encode(data).decode("ascii"),
        }
        try:
            # The alerts queue spaces Bot API calls, so a busy bot answers slowly.
            response = self._session.post(f"{self.alerts_url}/telegram/dm-document", json=body, timeout=120)
            response.raise_for_status()
            payload = response.json()
        except Exception as ex:
            self._logger.exception("could not send a document to chat %s", chat_id)
            return {"ok": False, "error": str(ex)[:300]}
        if isinstance(payload, dict) and payload.get("error"):
            error = payload["error"]
            return {"ok": False, "error": str(error.get("message") if isinstance(error, dict) else error)[:300]}
        result = payload.get("result") if isinstance(payload, dict) else None
        if isinstance(result, dict) and result.get("ok"):
            return {"ok": True, "error": ""}
        reason = result.get("error") if isinstance(result, dict) else ""
        return {"ok": False, "error": str(reason or "Telegram did not accept the document")}
