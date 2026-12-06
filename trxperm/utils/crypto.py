import hashlib

from coincurve import PublicKey
from coincurve.ecdsa import cdata_to_der, deserialize_compact
from Crypto.Hash import keccak

from trxperm.utils.addresses import normalize_address


def recover_signer(raw_data_hex: str, txid: str, signature_hex: str) -> str:
    digest = hashlib.sha256(bytes.fromhex(raw_data_hex)).digest()
    if digest.hex() != txid.lower():
        raise ValueError("TXID does not match SHA256(raw_data_hex)")
    signature = bytes.fromhex(signature_hex)
    # Current node compatibility permits up to three trailing bytes.
    if not 65 <= len(signature) <= 68 or signature[64] not in (0, 1):
        raise ValueError("Invalid TRON recoverable signature length or recovery byte")
    signature = signature[:65]
    key = PublicKey.from_signature_and_message(signature, digest, hasher=None)
    # libsecp verification expects low S; normalize only for verification.
    r = signature[:32]
    s = int.from_bytes(signature[32:64], "big")
    order = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
    normalized = r + min(s, order - s).to_bytes(32, "big")
    if not key.verify(cdata_to_der(deserialize_compact(normalized)), digest, hasher=None):
        raise ValueError("ECDSA verification failed")
    hashed = keccak.new(digest_bits=256, data=key.format(compressed=False)[1:]).digest()
    return normalize_address("41" + hashed[-20:].hex())
