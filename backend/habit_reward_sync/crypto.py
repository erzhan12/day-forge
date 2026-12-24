"""Encryption of stored habit-reward API keys with their own key (feature 0131)."""

from common.integration_crypto import decrypt_secret, encrypt_secret

_SETTING = "HABIT_REWARD_ENCRYPTION_KEY"
_SAFE_ERROR = (
    "Stored habit-reward API key could not be decrypted with the current"
    " HABIT_REWARD_ENCRYPTION_KEY. The key may have rotated; save the API key again."
)


def encrypt_api_key(plaintext: str) -> bytes:
    return encrypt_secret(plaintext, setting_name=_SETTING, secret_name="API key")


def decrypt_api_key(ciphertext: bytes | memoryview) -> str:
    return decrypt_secret(ciphertext, setting_name=_SETTING, safe_error=_SAFE_ERROR)
