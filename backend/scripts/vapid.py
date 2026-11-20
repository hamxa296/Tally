"""Make a VAPID key pair for Web Push (REQ-NOT-03). Run once: python -m scripts.vapid

Put the two lines it prints into the API's environment (Vercel → tally-api → Environment Variables).
Changing the keys later makes every phone's subscription stop working until the user turns
notifications on again, so keep them.
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def main() -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    private = b64(key.private_numbers().private_value.to_bytes(32, "big"))
    public = b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    print(f"TALLY_VAPID_PUBLIC_KEY={public}")
    print(f"TALLY_VAPID_PRIVATE_KEY={private}")


if __name__ == "__main__":
    main()
