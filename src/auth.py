import os
import uuid
import secrets
import hmac
import base64
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, Tuple, List
import pandas as pd
from sqlalchemy import text
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.exceptions import InvalidKey

from src.utils import get_logger

logger = get_logger("auth")


class Argon2Engine:
    """
    Cryptographic password hashing engine utilizing Argon2id KDF.
    Produces and verifies standard RFC 9106 PHC encoded strings.
    """
    SALT_SIZE = 16          # 128-bit cryptographically secure pseudorandom salt
    KEY_LENGTH = 32         # 256-bit derived key length
    ITERATIONS = 2          # OWASP recommended time cost
    LANES = 4               # Degree of parallelism
    MEMORY_COST = 65536     # 64 MiB memory hardness

    @classmethod
    def hash(cls, password: str) -> str:
        """Derives a standard RFC 9106 PHC encoded Argon2id password hash."""
        if not password or not isinstance(password, str):
            raise ValueError("Password must be a non-empty string.")
        salt = os.urandom(cls.SALT_SIZE)
        kdf = Argon2id(
            salt=salt,
            length=cls.KEY_LENGTH,
            iterations=cls.ITERATIONS,
            lanes=cls.LANES,
            memory_cost=cls.MEMORY_COST
        )
        return kdf.derive_phc_encoded(password.encode("utf-8"))

    @classmethod
    def verify(cls, password: str, hashed: str) -> bool:
        """
        Constant-time verification of plaintext password against stored hash.
        Primary: Standard PHC string format ($argon2id$v=19$...).
        Secondary fallback: Custom salt$hash format.
        """
        if not password or not hashed or not isinstance(password, str) or not isinstance(hashed, str):
            return False

        pw_bytes = password.encode("utf-8")

        # 1. Primary: Standard PHC encoded format
        if hashed.startswith("$argon2id$"):
            try:
                Argon2id.verify_phc_encoded(pw_bytes, hashed)
                return True
            except (InvalidKey, ValueError, TypeError, Exception):
                return False

        # 2. Secondary fallback: Custom salt$hash format
        if "$" in hashed:
            parts = hashed.split("$", 1)
            try:
                salt_bytes = base64.b64decode(parts[0])
                expected_hash = base64.b64decode(parts[1])
                kdf = Argon2id(
                    salt=salt_bytes,
                    length=len(expected_hash),
                    iterations=cls.ITERATIONS,
                    lanes=cls.LANES,
                    memory_cost=cls.MEMORY_COST
                )
                derived = kdf.derive(pw_bytes)
                return hmac.compare_digest(derived, expected_hash)
            except Exception:
                return False

        return False

    @classmethod
    def hash_password(cls, password: str) -> str:
        """Alias for hash to support callers expecting hash_password."""
        return cls.hash(password)

    @classmethod
    def verify_password(cls, password: str, hashed: str) -> bool:
        """Alias for verify to support callers expecting verify_password."""
        return cls.verify(password, hashed)


# =============================================================================
# ROLE-BASED ACCESS CONTROL (RBAC) PERMISSIONS MATRIX
# =============================================================================

PAGE_PERMISSIONS: Dict[str, List[str]] = {
    # Full canonical titles
    "Executive Overview": ["ADMIN", "ANALYST"],
    "Spatial/Temporal Analysis": ["ADMIN", "ANALYST"],
    "Exceedance Patterns": ["ADMIN", "ANALYST"],
    "Weather Correlation": ["ADMIN", "ANALYST"],
    "Station Inspector": ["ADMIN", "ANALYST"],
    "Data Pipeline Operations": ["ADMIN"],
    "User Administration": ["ADMIN"],
    # Short dashboard labels
    "Dashboard": ["ADMIN", "ANALYST"],
    "Stations": ["ADMIN", "ANALYST"],
    "Time-Series": ["ADMIN", "ANALYST"],
    "Exceedances": ["ADMIN", "ANALYST"],
    "Data Quality": ["ADMIN", "ANALYST"],
    "Data Explorer": ["ADMIN", "ANALYST"],
    "Pipeline": ["ADMIN"],
    "User Admin": ["ADMIN"],
}

ACTION_PERMISSIONS: Dict[str, List[str]] = {
    "view_dashboard": ["ADMIN", "ANALYST"],
    "apply_filters": ["ADMIN", "ANALYST"],
    "filter_data": ["ADMIN", "ANALYST"],
    "download_reports": ["ADMIN", "ANALYST"],
    "view_reports": ["ADMIN", "ANALYST"],
    "export_data": ["ADMIN", "ANALYST"],
    "manage_users": ["ADMIN"],
    "create_user": ["ADMIN"],
    "deactivate_user": ["ADMIN"],
    "trigger_pipeline": ["ADMIN"],
    "trigger_spark_pipeline": ["ADMIN"],
    "trigger_ingestion": ["ADMIN"],
}


def is_authorized(role: Optional[str], resource: str, action: Optional[str] = None) -> bool:
    """
    Evaluates whether a given role is authorized to access a page or execute an action.
    Defaults to deny-all for unknown or invalid roles.
    """
    if not role or not isinstance(role, str):
        return False
    clean_role = role.strip().upper()
    if clean_role not in ("ADMIN", "ANALYST"):
        return False

    targets = [resource]
    if action:
        targets.append(action)

    for target in targets:
        clean_target = target.strip() if isinstance(target, str) else ""
        if not clean_target:
            continue
        # Direct key checks
        if clean_target in PAGE_PERMISSIONS:
            return clean_role in PAGE_PERMISSIONS[clean_target]
        if clean_target in ACTION_PERMISSIONS:
            return clean_role in ACTION_PERMISSIONS[clean_target]
        # Case-insensitive checks
        for name, allowed in PAGE_PERMISSIONS.items():
            if name.lower() == clean_target.lower():
                return clean_role in allowed
        for name, allowed in ACTION_PERMISSIONS.items():
            if name.lower() == clean_target.lower():
                return clean_role in allowed

    return False


# =============================================================================
# AUTHENTICATION MANAGER
# =============================================================================

class AuthManager:
    """
    PostgreSQL-backed Authentication & Role-Based Access Control Engine.
    Handles user lifecycle, Argon2id hashing, session tokens, and RBAC authorization.
    Strictly integrates with PostgreSQL air_quality_dw without SQLite fallback.
    """

    def __init__(self, db_manager=None):
        if db_manager is None:
            from src.db import db_manager as default_db_mgr
            self.db = default_db_mgr
        else:
            self.db = db_manager

    def is_authorized(self, role: Optional[str], resource: str, action: Optional[str] = None) -> bool:
        """Evaluates whether role is authorized to access resource or action."""
        return is_authorized(role, resource, action)

    @property
    def users(self) -> Dict[str, Any]:
        """Provides access to simulated user store when running against test double."""
        return getattr(self.db, "users", {})

    @property
    def sessions(self) -> Dict[str, Any]:
        """Provides access to simulated session store when running against test double."""
        return getattr(self.db, "sessions", {})

    def hash_password(self, password: str) -> str:
        """Derives a secure RFC 9106 PHC-encoded Argon2id password hash."""
        return Argon2Engine.hash(password)

    def verify_password(self, password: str, hashed: str) -> bool:
        """Constant-time verification of candidate password against stored Argon2id hash."""
        return Argon2Engine.verify(password, hashed)

    def authenticate_user(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        """
        Validates username and password against PostgreSQL. On success, updates last_login
        and returns user dictionary (user_id, username, email, role).
        Returns None on any authentication or database failure.
        """
        if not username or not password or not isinstance(username, str) or not isinstance(password, str):
            return None
        if not self.db.is_postgres_connected:
            return None

        engine = self.db.get_engine()
        if engine is None:
            return None

        query = text("""
            SELECT user_id, username, email, password_hash, role, is_active
            FROM users
            WHERE LOWER(username) = LOWER(:username);
        """)

        try:
            with engine.connect() as conn:
                row = conn.execute(query, {"username": username.strip()}).fetchone()

            if not row:
                return None

            user_id, uname, email, pw_hash, role, is_active = row
            if not is_active:
                logger.warning(f"Authentication rejected: User '{uname}' is deactivated.")
                return None

            if not self.verify_password(password, pw_hash):
                logger.warning(f"Authentication failed: Invalid credentials for '{uname}'.")
                return None

            # Update last_login timestamp
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE user_id = :uid;"),
                    {"uid": user_id}
                )

            logger.info(f"User '{uname}' successfully authenticated (Role: {role}).")
            return {
                "user_id": user_id,
                "username": uname,
                "email": email or "",
                "role": role
            }
        except Exception as e:
            logger.error(f"Error during user authentication: {e}")
            return None

    def create_session(self, user_id: str, duration_hours: int = 8) -> str:
        """
        Generates an unguessable 64-character session token and stores it in PostgreSQL
        with an expiration timestamp. Returns session_id.
        """
        if not user_id or not self.db.is_postgres_connected:
            return ""

        engine = self.db.get_engine()
        if engine is None:
            return ""

        session_id = secrets.token_hex(32)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=duration_hours)

        query = text("""
            INSERT INTO user_sessions (session_id, user_id, created_at, expires_at, is_active)
            VALUES (:session_id, :user_id, :created_at, :expires_at, TRUE);
        """)

        try:
            with engine.begin() as conn:
                conn.execute(query, {
                    "session_id": session_id,
                    "user_id": str(user_id).strip(),
                    "created_at": now,
                    "expires_at": expires_at
                })
            logger.info(f"Created session {session_id[:8]}... for user {user_id} (Expires: {expires_at.isoformat()}).")
            return session_id
        except Exception as e:
            logger.error(f"Failed to create session for user {user_id}: {e}")
            return ""

    def validate_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """
        Validates session existence, user active status, session active flag,
        and ensures expires_at > CURRENT_TIMESTAMP. Returns user dict + session_id or None.
        """
        if not session_id or not isinstance(session_id, str) or not session_id.strip():
            return None
        if not self.db.is_postgres_connected:
            return None

        engine = self.db.get_engine()
        if engine is None:
            return None

        query = text("""
            SELECT s.session_id, s.user_id, s.expires_at,
                   u.username, u.email, u.role
            FROM user_sessions s
            JOIN users u ON s.user_id = u.user_id
            WHERE s.session_id = :session_id
              AND s.is_active = TRUE
              AND u.is_active = TRUE
              AND s.expires_at > CURRENT_TIMESTAMP;
        """)

        try:
            with engine.connect() as conn:
                row = conn.execute(query, {"session_id": session_id.strip()}).fetchone()

            if not row:
                return None

            sid, uid, expires_at, uname, email, role = row

            # Layered expiration check in Python
            if expires_at is not None:
                exp = expires_at
                if isinstance(exp, str):
                    try:
                        exp = datetime.fromisoformat(exp.replace("Z", "+00:00"))
                    except Exception:
                        return None
                if isinstance(exp, datetime):
                    if exp.tzinfo is None:
                        exp = exp.replace(tzinfo=timezone.utc)
                    if exp <= datetime.now(timezone.utc):
                        return None

            return {
                "user_id": uid,
                "username": uname,
                "email": email or "",
                "role": role,
                "session_id": sid
            }
        except Exception as e:
            logger.error(f"Failed to validate session {session_id[:8]}...: {e}")
            return None

    def invalidate_session(self, session_id: str) -> bool:
        """Terminates an active session token (logout)."""
        if not session_id or not isinstance(session_id, str) or not session_id.strip():
            return False
        if not self.db.is_postgres_connected:
            return False

        engine = self.db.get_engine()
        if engine is None:
            return False

        sid = session_id.strip()
        try:
            with engine.connect() as conn:
                check = conn.execute(
                    text("SELECT 1 FROM user_sessions WHERE session_id = :sid AND is_active = TRUE;"),
                    {"sid": sid}
                ).fetchone()

            if not check:
                return False

            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE user_sessions SET is_active = FALSE WHERE session_id = :sid;"),
                    {"sid": sid}
                )
            logger.info(f"Session {sid[:8]}... invalidated successfully.")
            return True
        except Exception as e:
            logger.error(f"Failed to invalidate session: {e}")
            return False

    def create_user(self, username: str, email: str, password: str, role: str) -> Tuple[bool, str]:
        """
        Creates a new user account with role validation ('ADMIN' or 'ANALYST').
        Enforces unique username and email constraints.
        """
        if not self.db.is_postgres_connected:
            return False, "Database connection unavailable."

        if not username or not str(username).strip():
            return False, "Username cannot be empty."
        if not email or not str(email).strip():
            return False, "Email cannot be empty."
        if not password or not str(password):
            return False, "Password cannot be empty."

        if role not in ("ADMIN", "ANALYST"):
            return False, "Role must be either 'ADMIN' or 'ANALYST'."
        clean_role = role

        uname = str(username).strip()
        em = str(email).strip()

        engine = self.db.get_engine()
        if engine is None:
            return False, "Database engine unavailable."

        check_query = text("""
            SELECT username, email FROM users
            WHERE LOWER(username) = LOWER(:username)
               OR (email IS NOT NULL AND email != '' AND LOWER(email) = LOWER(:email));
        """)

        try:
            with engine.connect() as conn:
                existing = conn.execute(check_query, {"username": uname, "email": em}).fetchone()

            if existing:
                if (existing[0] or "").lower() == uname.lower():
                    return False, f"Username '{uname}' already exists."
                return False, f"Email '{em}' is already registered."

            user_id = str(uuid.uuid4())
            pw_hash = self.hash_password(password)

            insert_query = text("""
                INSERT INTO users (user_id, username, email, password_hash, role, is_active, created_at, updated_at)
                VALUES (:user_id, :username, :email, :password_hash, :role, TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);
            """)

            with engine.begin() as conn:
                conn.execute(insert_query, {
                    "user_id": user_id,
                    "username": uname,
                    "email": em,
                    "password_hash": pw_hash,
                    "role": clean_role
                })

            logger.info(f"Created user '{uname}' (Role: {clean_role}, ID: {user_id}).")
            return True, f"User '{uname}' created successfully."
        except Exception as e:
            logger.error(f"Failed to create user '{uname}': {e}")
            return False, f"Database error: {str(e)}"

    def deactivate_user(self, user_id: str) -> bool:
        """
        Deactivates a user account and terminates all active sessions for that user.
        Protects against deactivating the sole remaining active administrator.
        """
        if not user_id or not self.db.is_postgres_connected:
            return False

        engine = self.db.get_engine()
        if engine is None:
            return False

        uid = str(user_id).strip()
        try:
            with engine.connect() as conn:
                user = conn.execute(
                    text("SELECT role, is_active FROM users WHERE user_id = :uid;"),
                    {"uid": uid}
                ).fetchone()

                if not user:
                    return False

                # Prevent deactivating the last active admin
                role, is_active = user
                if role == "ADMIN" and is_active:
                    admin_count = conn.execute(
                        text("SELECT COUNT(*) FROM users WHERE role = 'ADMIN' AND is_active = TRUE AND user_id != :uid;"),
                        {"uid": uid}
                    ).scalar()
                    if admin_count == 0:
                        logger.warning(f"Deactivation refused: User {uid} is the sole remaining active ADMIN.")
                        return False

            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE users SET is_active = FALSE, updated_at = CURRENT_TIMESTAMP WHERE user_id = :uid;"),
                    {"uid": uid}
                )
                conn.execute(
                    text("UPDATE user_sessions SET is_active = FALSE WHERE user_id = :uid;"),
                    {"uid": uid}
                )

            logger.info(f"User {uid} deactivated and sessions invalidated.")
            return True
        except Exception as e:
            logger.error(f"Failed to deactivate user {uid}: {e}")
            return False

    def list_users(self) -> pd.DataFrame:
        """Returns a DataFrame of all registered accounts (strictly excluding password_hash)."""
        if not self.db.is_postgres_connected:
            return pd.DataFrame(columns=["user_id", "username", "email", "role", "is_active", "created_at", "last_login"])

        query = """
            SELECT user_id, username, email, role, is_active, created_at, last_login
            FROM users
            ORDER BY created_at DESC;
        """
        df = self.db.fetch_dataframe(query)
        if "password_hash" in df.columns:
            df = df.drop(columns=["password_hash"])
        return df

    def bootstrap_default_users(self) -> None:
        """
        Initializes default ADMIN and ANALYST accounts from environment variables
        if they do not already exist in PostgreSQL.
        """
        if not self.db.is_postgres_connected:
            logger.warning("PostgreSQL offline. Skipping user bootstrapping.")
            return

        admin_username = os.getenv("ADMIN_USERNAME") or os.getenv("ADMIN_DEFAULT_USER") or "admin"
        admin_password = os.getenv("ADMIN_PASSWORD") or os.getenv("ADMIN_DEFAULT_PASSWORD") or "Admin@AirLens2025"
        admin_email = os.getenv("ADMIN_EMAIL") or os.getenv("ADMIN_DEFAULT_EMAIL") or "admin@airlens.org"

        analyst_username = os.getenv("ANALYST_USERNAME") or os.getenv("ANALYST_DEFAULT_USER") or "analyst"
        analyst_password = os.getenv("ANALYST_PASSWORD") or os.getenv("ANALYST_DEFAULT_PASSWORD") or "Analyst@AirLens2025"
        analyst_email = os.getenv("ANALYST_EMAIL") or os.getenv("ANALYST_DEFAULT_EMAIL") or "analyst@airlens.org"

        engine = self.db.get_engine()
        if engine is None:
            return

        try:
            with engine.connect() as conn:
                has_admin = conn.execute(
                    text("SELECT 1 FROM users WHERE LOWER(username) = LOWER(:u);"),
                    {"u": admin_username.strip()}
                ).fetchone()

                has_analyst = conn.execute(
                    text("SELECT 1 FROM users WHERE LOWER(username) = LOWER(:u);"),
                    {"u": analyst_username.strip()}
                ).fetchone()

            if not has_admin:
                ok, msg = self.create_user(admin_username, admin_email, admin_password, "ADMIN")
                if ok:
                    logger.info(f"Bootstrapped default ADMIN user: '{admin_username}'")
                else:
                    logger.warning(f"Could not bootstrap ADMIN: {msg}")

            if not has_analyst:
                ok, msg = self.create_user(analyst_username, analyst_email, analyst_password, "ANALYST")
                if ok:
                    logger.info(f"Bootstrapped default ANALYST user: '{analyst_username}'")
                else:
                    logger.warning(f"Could not bootstrap ANALYST: {msg}")
        except Exception as e:
            logger.error(f"Error during default user bootstrapping: {e}")


# Global singleton
auth_manager = AuthManager()
