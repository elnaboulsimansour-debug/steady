"""Max licence keys, owner side. Not needed while Max is free (steady/licence.py REQUIRED = False).

  python tools/licence_tool.py new-keys  ~/steady-licence-private.txt   once: makes the key pair
      -> writes the PRIVATE key to that file (keep it secret and OUT of the repository and of any chat),
         prints the public key to paste into steady/licence.py PUBLIC_KEY
  python tools/licence_tool.py make ~/steady-licence-private.txt "Customer name"
      -> prints a STEADY-MAX-... key for that customer
"""
import datetime
import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from steady import licence as L  # noqa: E402


def main(argv):
    if len(argv) >= 2 and argv[0] == "new-keys":
        path = os.path.expanduser(argv[1])
        if os.path.exists(path):
            sys.exit(f"{path} exists - not overwriting a private key")
        sk = secrets.token_bytes(32)
        with open(path, "w") as f:
            f.write(sk.hex() + "\n")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        print("private key written to", path)
        print("PUBLIC_KEY =", repr(L.public_key(sk).hex()))
        return
    if len(argv) >= 3 and argv[0] == "make":
        sk_hex = open(os.path.expanduser(argv[1])).read().strip()
        key = L.make_key(sk_hex, argv[2], datetime.date.today().isoformat())
        assert L.check(key, L.public_key(bytes.fromhex(sk_hex)).hex())
        print(key)
        return
    print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
