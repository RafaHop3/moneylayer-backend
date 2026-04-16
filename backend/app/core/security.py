import os
import time
import hashlib
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import base64

class SecurityLockdownError(Exception):
    """Raised when the system enters lockdown mode due to security failures."""
    pass

class MoneyLayerSecurity:
    def __init__(self):
        # Master Key must be in environment variables (KEK - Key Encryption Key)
        self.master_key = os.getenv("MONEYLAYER_MASTER_KEY")
        if not self.master_key:
            # Full Lockdown if no Master Key
            raise SecurityLockdownError("CRITICAL: MASTER_KEY not detected. System in Lockdown.")
        
        try:
            self.fernet_master = Fernet(self.master_key.encode())
        except Exception:
            raise SecurityLockdownError("CRITICAL: Invalid MASTER_KEY format.")

    def generate_data_key(self) -> str:
        """Generates a new Data Key (DEK)."""
        return Fernet.generate_key().decode()

    def encrypt_data_key(self, data_key: str) -> str:
        """Encrypts a Data Key using the Master Key."""
        return self.fernet_master.encrypt(data_key.encode()).decode()

    def decrypt_data_key(self, encrypted_data_key: str) -> str:
        """Decrypts a Data Key using the Master Key."""
        return self.fernet_master.decrypt(encrypted_data_key.encode()).decode()

    def encrypt_pii(self, data: str, data_key: str) -> str:
        """Encrypts PII data using a Data Key."""
        f = Fernet(data_key.encode())
        return f.encrypt(data.encode()).decode()

    def decrypt_pii(self, encrypted_data: str, data_key: str) -> str:
        """Decrypts PII data using a Data Key."""
        f = Fernet(data_key.encode())
        return f.decrypt(encrypted_data.encode()).decode()

    @staticmethod
    def calculate_ledger_hash(prev_hash: str, amount: float, member_id: int, type_taxa: str) -> tuple[str, str, int]:
        """
        Generates a secure SHA-256 hash for the ledger chaining.
        Includes nonce and timestamp_nanos for collision/replay protection.
        """
        nonce = os.urandom(16).hex()
        timestamp_nanos = time.time_ns()
        
        payload = f"{prev_hash}|{amount}|{member_id}|{type_taxa}|{nonce}|{timestamp_nanos}"
        current_hash = hashlib.sha256(payload.encode()).hexdigest()
        
        return current_hash, nonce, timestamp_nanos

    def rotate_master_key(self, new_master_key: str, old_data_keys: list[str]) -> list[str]:
        """
        Example logic for key rotation: Re-encrypts all Data Keys with a new Master Key.
        """
        new_fernet = Fernet(new_master_key.encode())
        updated_keys = []
        for dk_enc in old_data_keys:
            dk_plain = self.fernet_master.decrypt(dk_enc.encode()).decode()
            updated_keys.append(new_fernet.encrypt(dk_plain.encode()).decode())
        return updated_keys

# Singleton instance
try:
    security_vault = MoneyLayerSecurity()
except SecurityLockdownError as e:
    print(f"⚠️ {e}")
    security_vault = None
