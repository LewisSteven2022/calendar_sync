from cryptography.fernet import Fernet, InvalidToken


def encrypt_secret(key: str, plaintext: str) -> str:
    return Fernet(key.encode("utf-8")).encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(key: str, token: str) -> str:
    try:
        return Fernet(key.encode("utf-8")).decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Could not decrypt stored credential") from exc
