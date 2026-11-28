from cryptography.fernet import Fernet

from calbridge.crypto import decrypt_secret, encrypt_secret


def test_encrypt_round_trip():
    key = Fernet.generate_key().decode()
    token = encrypt_secret(key, "xxxx-xxxx-xxxx-xxxx")
    assert token != "xxxx-xxxx-xxxx-xxxx"
    assert decrypt_secret(key, token) == "xxxx-xxxx-xxxx-xxxx"
