"""Strict Base58Check / 21-byte TRON HEX conversion, without a wallet API."""

import hashlib
import hmac
import re

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _checksum(raw: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]


def normalize_address(value: str) -> str:
    value = value.strip()
    hexadecimal = value[2:] if value.startswith(("0x", "0X")) else value
    if re.fullmatch(r"41[0-9a-fA-F]{40}", hexadecimal):
        raw = bytes.fromhex(hexadecimal)
        data = raw + _checksum(raw)
        number = int.from_bytes(data, "big")
        result = ""
        while number:
            number, mod = divmod(number, 58)
            result = ALPHABET[mod] + result
        return result
    if len(value) != 34 or not value.startswith("T"):
        raise ValueError("Expected TRON Mainnet Base58Check or 41-prefixed HEX address")
    number = 0
    for char in value:
        if char not in ALPHABET:
            raise ValueError("Invalid Base58 character")
        number = number * 58 + ALPHABET.index(char)
    data = number.to_bytes((number.bit_length() + 7) // 8, "big")
    if len(data) != 25 or data[0] != 0x41 or not hmac.compare_digest(data[-4:], _checksum(data[:-4])):
        raise ValueError("Invalid TRON address checksum or network prefix")
    return value


def to_hex(value: str) -> str:
    normalized = normalize_address(value)
    number = 0
    for char in normalized:
        number = number * 58 + ALPHABET.index(char)
    return number.to_bytes(25, "big")[:21].hex()


def short(value: str) -> str:
    return f"{value[:6]}...{value[-5:]}"
