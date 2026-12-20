"""Ошибка API с понятным текстом для пользователя."""

RECONNECT_TEXT = "Доступ к аккаунту истёк или был отозван. Переподключи аккаунт кнопкой «Подключить»."


class ApiError(Exception):
    def __init__(self, code: str, message: str = "", friendly: str = "", reconnect: bool = False):
        self.code = code or "unknown"
        self.message = message or ""
        self.reconnect = reconnect
        self.friendly = friendly or (RECONNECT_TEXT if reconnect else
                                     f"Ошибка: {self.message or self.code}")
        super().__init__(f"{self.code}: {self.message}")
