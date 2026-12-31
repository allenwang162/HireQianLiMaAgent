"""One macOS Keychain item per workspace. No CLI, generic backend or disk fallback."""
from contextlib import contextmanager
import json
import sys
from uuid import UUID


class KeychainUnavailable(Exception):
    pass


class MacKeychain:
    available = sys.platform == "darwin"
    service = "HireQianLiMa.model"

    def __init__(self, root):
        self.root = root

    @contextmanager
    def transaction(self):
        if not self.available:
            raise KeychainUnavailable
        import fcntl
        with (self.root / "model.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def _backend(self):
        from keyring.backends.macOS import Keyring
        return Keyring()

    def read(self, account):
        try:
            value = self._backend().get_password(self.service, UUID(account).hex)
            return json.loads(value) if value else None
        except Exception:
            raise KeychainUnavailable from None

    def write(self, account, value):
        try:
            self._backend().set_password(self.service, UUID(account).hex, json.dumps(value))
            if self.read(account) != value:
                raise KeychainUnavailable
        except Exception:
            raise KeychainUnavailable from None

    def delete(self, account):
        try:
            if self.read(account) is not None:
                self._backend().delete_password(self.service, UUID(account).hex)
            if self.read(account) is not None:
                raise KeychainUnavailable
        except Exception:
            raise KeychainUnavailable from None
