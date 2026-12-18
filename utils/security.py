import hashlib
from cryptography.fernet import Fernet, InvalidToken

class TokenCipher:
    """Encrypt managed bot tokens before storing them."""
    def __init__(self, key: str):
        try:
            self._fernet = Fernet(key.encode("utf-8"))
        except Exception as exc:
            raise RuntimeError("ENCRYPTION_KEY معتبر نیست؛ کلید Fernet بسازید.") from exc

    def encrypt(self, token: str) -> str:
        return self._fernet.encrypt(token.encode()).decode("ascii")

    def decrypt(self, encrypted: str) -> str:
        try:
            return self._fernet.decrypt(encrypted.encode("ascii")).decode()
        except InvalidToken as exc:
            raise RuntimeError("کلید رمزنگاری تغییر کرده یا اشتباه است.") from exc

    @staticmethod
    def fingerprint(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()
