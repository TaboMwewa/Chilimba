"""Proving who sent a message.

Every agent has a private key that never leaves it. The network only knows the
matching public key, so it can check a signature but can't make one.
"""
import json
import uuid
from dataclasses import dataclass, field, replace

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


@dataclass(frozen=True)
class Message:
    sender: str
    kind: str
    body: dict
    number: int = 0         # 1, 2, 3... counted separately by each sender
    signature: bytes = b""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def signed_part(self) -> bytes:
        """Everything the signature covers. Change any of it and the check fails."""
        parts = [self.id, self.sender, self.kind, self.body, self.number]
        return json.dumps(parts, sort_keys=True).encode()


def public_text(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes_raw().hex()


def new_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def sign(key: Ed25519PrivateKey, sender: str, kind: str, body: dict,
         number: int = 0) -> Message:
    unsigned = Message(sender, kind, body, number)
    return replace(unsigned, signature=key.sign(unsigned.signed_part()))


def signed_by(message: Message, public_key: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(message.signature, message.signed_part())
        return True
    except InvalidSignature:
        return False
