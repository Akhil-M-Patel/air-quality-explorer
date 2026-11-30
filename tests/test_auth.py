"""
Automated Unit Tests for Authentication & Password Hashing Engine
Tests Argon2id hashing, RFC 9106 PHC verification, user creation,
role enforcement (ADMIN vs ANALYST), user deactivation, and bootstrapping.
Strictly PostgreSQL-compliant; zero SQLite fallback.
"""

import pytest
import os
import pandas as pd
from src.auth import AuthManager
from tests.mock_db_helper import MockDatabaseManager


@pytest.fixture
def mock_db():
    return MockDatabaseManager()


@pytest.fixture
def auth_mgr(mock_db):
    return AuthManager(db_manager=mock_db)


# =============================================================================
# 1. ARGON2ID HASHING & VERIFICATION TESTS (7 tests)
# =============================================================================

def test_argon2id_hash_format(auth_mgr):
    """Test that hash_password produces a valid RFC 9106 Argon2id PHC string."""
    hashed = auth_mgr.hash_password("ValidPassword123!")
    assert isinstance(hashed, str)
    assert hashed.startswith("$argon2id$v=19$m=65536,t=2,p=4$")
    assert len(hashed) == 97


def test_argon2id_salt_randomness(auth_mgr):
    """Test that two hashes of the identical password produce distinct salted outputs."""
    h1 = auth_mgr.hash_password("IdenticalPassword#1")
    h2 = auth_mgr.hash_password("IdenticalPassword#1")
    assert h1 != h2
    assert auth_mgr.verify_password("IdenticalPassword#1", h1) is True
    assert auth_mgr.verify_password("IdenticalPassword#1", h2) is True


def test_argon2id_verify_correct_password(auth_mgr):
    """Test successful verification with matching plaintext password."""
    hashed = auth_mgr.hash_password("SecretAirLens2026!")
    assert auth_mgr.verify_password("SecretAirLens2026!", hashed) is True


def test_argon2id_verify_incorrect_password(auth_mgr):
    """Test rejection when plaintext password does not match."""
    hashed = auth_mgr.hash_password("SecretAirLens2026!")
    assert auth_mgr.verify_password("WrongPassword!", hashed) is False


def test_argon2id_verify_tampered_hash(auth_mgr):
    """Test that tampering with hash string safely returns False."""
    hashed = auth_mgr.hash_password("SecretAirLens2026!")
    tampered = hashed[:-4] + "AAAA"
    assert auth_mgr.verify_password("SecretAirLens2026!", tampered) is False


def test_argon2id_verify_malformed_inputs(auth_mgr):
    """Test that non-string, empty, or malformed inputs return False without throwing exceptions."""
    assert auth_mgr.verify_password("", "some_hash") is False
    assert auth_mgr.verify_password("password", "") is False
    assert auth_mgr.verify_password("password", "invalid_phc_format") is False
    assert auth_mgr.verify_password(None, None) is False


def test_argon2id_unicode_and_length_boundaries(auth_mgr):
    """Test hashing passwords with unicode/emojis and long input strings."""
    unicode_pass = "AirLens🌿Exposure#2026!🚀"
    h_unicode = auth_mgr.hash_password(unicode_pass)
    assert auth_mgr.verify_password(unicode_pass, h_unicode) is True

    long_pass = "A" * 1000 + "B" * 1000 + "!9#"
    h_long = auth_mgr.hash_password(long_pass)
    assert auth_mgr.verify_password(long_pass, h_long) is True


# =============================================================================
# 2. USER CREATION & ROLE ENFORCEMENT TESTS (6 tests)
# =============================================================================

def test_create_user_admin_success(auth_mgr, mock_db):
    """Test creating a valid user with ADMIN role."""
    ok, msg = auth_mgr.create_user("admin_john", "john@airlens.local", "Admin@123456", "ADMIN")
    assert ok is True
    assert "successfully" in msg.lower()

    # Verify stored in mock database
    user_record = next((u for u in mock_db.users.values() if u["username"] == "admin_john"), None)
    assert user_record is not None
    assert user_record["role"] == "ADMIN"
    assert user_record["is_active"] is True
    assert user_record["password_hash"].startswith("$argon2id$")
    assert user_record["password_hash"] != "Admin@123456"


def test_create_user_analyst_success(auth_mgr, mock_db):
    """Test creating a valid user with ANALYST role."""
    ok, msg = auth_mgr.create_user("analyst_sarah", "sarah@airlens.local", "Analyst@123456", "ANALYST")
    assert ok is True
    assert "successfully" in msg.lower()

    user_record = next((u for u in mock_db.users.values() if u["username"] == "analyst_sarah"), None)
    assert user_record is not None
    assert user_record["role"] == "ANALYST"


def test_create_user_invalid_role_rejection(auth_mgr):
    """Test that roles other than 'ADMIN' and 'ANALYST' are strictly rejected."""
    for invalid_role in ["SUPERUSER", "GUEST", "OPERATOR", "", "admin", "analyst", None]:
        ok, msg = auth_mgr.create_user(f"user_{invalid_role}", f"{invalid_role}@test.com", "Pass@123", invalid_role)
        assert ok is False
        assert "role" in msg.lower()


def test_create_user_duplicate_username_rejection(auth_mgr):
    """Test that creating a user with an already existing username is rejected."""
    ok1, _ = auth_mgr.create_user("dup_user", "email1@test.com", "Pass@123", "ANALYST")
    assert ok1 is True
    ok2, msg2 = auth_mgr.create_user("dup_user", "email2@test.com", "Pass@456", "ANALYST")
    assert ok2 is False
    assert "already exists" in msg2.lower() or "duplicate" in msg2.lower()


def test_create_user_duplicate_email_rejection(auth_mgr):
    """Test that creating a user with an already registered email is rejected."""
    ok1, _ = auth_mgr.create_user("user_one", "shared@test.com", "Pass@123", "ANALYST")
    assert ok1 is True
    ok2, msg2 = auth_mgr.create_user("user_two", "shared@test.com", "Pass@456", "ANALYST")
    assert ok2 is False
    assert "already exists" in msg2.lower() or "email" in msg2.lower()


def test_create_user_empty_fields_rejection(auth_mgr):
    """Test validation rejection when required parameters are missing."""
    assert auth_mgr.create_user("", "e@test.com", "p", "ADMIN")[0] is False
    assert auth_mgr.create_user("u", "", "p", "ADMIN")[0] is False
    assert auth_mgr.create_user("u", "e@test.com", "", "ADMIN")[0] is False


# =============================================================================
# 3. USER AUTHENTICATION TESTS (5 tests)
# =============================================================================

def test_authenticate_user_valid_admin(auth_mgr):
    """Test authenticating an active admin user."""
    auth_mgr.create_user("chief_admin", "chief@airlens.local", "StrongPass@123", "ADMIN")
    user = auth_mgr.authenticate_user("chief_admin", "StrongPass@123")
    assert user is not None
    assert user["username"] == "chief_admin"
    assert user["role"] == "ADMIN"
    assert user["email"] == "chief@airlens.local"
    assert "password_hash" not in user


def test_authenticate_user_valid_analyst(auth_mgr):
    """Test authenticating an active analyst user."""
    auth_mgr.create_user("analyst_leo", "leo@airlens.local", "AnalystPass@123", "ANALYST")
    user = auth_mgr.authenticate_user("analyst_leo", "AnalystPass@123")
    assert user is not None
    assert user["role"] == "ANALYST"


def test_authenticate_user_incorrect_password(auth_mgr):
    """Test that incorrect password returns None."""
    auth_mgr.create_user("analyst_bob", "bob@airlens.local", "CorrectPass@123", "ANALYST")
    assert auth_mgr.authenticate_user("analyst_bob", "IncorrectPass@123") is None


def test_authenticate_user_nonexistent_user(auth_mgr):
    """Test that authenticating a non-existent user returns None."""
    assert auth_mgr.authenticate_user("ghost_user", "AnyPassword@123") is None


def test_authenticate_user_deactivated_account(auth_mgr, mock_db):
    """Test that deactivated accounts cannot authenticate."""
    auth_mgr.create_user("disabled_user", "disabled@airlens.local", "ValidPass@123", "ANALYST")
    user_id = next(u["user_id"] for u in mock_db.users.values() if u["username"] == "disabled_user")
    auth_mgr.deactivate_user(user_id)

    assert auth_mgr.authenticate_user("disabled_user", "ValidPass@123") is None


# =============================================================================
# 4. USER ADMINISTRATION & LISTING TESTS (3 tests)
# =============================================================================

def test_deactivate_user_success(auth_mgr, mock_db):
    """Test deactivating an existing active user."""
    auth_mgr.create_user("temp_user", "temp@airlens.local", "Pass@123", "ANALYST")
    user_id = next(u["user_id"] for u in mock_db.users.values() if u["username"] == "temp_user")
    assert auth_mgr.deactivate_user(user_id) is True
    assert mock_db.users[user_id]["is_active"] is False


def test_deactivate_user_nonexistent(auth_mgr):
    """Test deactivating a non-existent user ID returns False."""
    assert auth_mgr.deactivate_user("non-existent-uuid") is False


def test_list_users_structure(auth_mgr):
    """Test that list_users returns DataFrame without password hash columns."""
    auth_mgr.create_user("u1", "u1@test.com", "P@1", "ADMIN")
    auth_mgr.create_user("u2", "u2@test.com", "P@2", "ANALYST")

    df = auth_mgr.list_users()
    assert isinstance(df, pd.DataFrame)
    assert len(df) >= 2
    assert "user_id" in df.columns
    assert "username" in df.columns
    assert "role" in df.columns
    assert "password_hash" not in df.columns


# =============================================================================
# 5. ENVIRONMENT BOOTSTRAPPING TEST (1 test)
# =============================================================================

def test_bootstrap_default_users_from_env(auth_mgr, monkeypatch):
    """Test initial seeding of admin and analyst from environment variables and idempotency."""
    monkeypatch.setenv("ADMIN_USERNAME", "custom_admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "CustomAdmin@123")
    monkeypatch.setenv("ADMIN_EMAIL", "custom_admin@airlens.local")
    monkeypatch.setenv("ANALYST_USERNAME", "custom_analyst")
    monkeypatch.setenv("ANALYST_PASSWORD", "CustomAnalyst@123")
    monkeypatch.setenv("ANALYST_EMAIL", "custom_analyst@airlens.local")

    auth_mgr.bootstrap_default_users()
    auth_mgr.bootstrap_default_users()  # Assert idempotent execution

    admin_user = auth_mgr.authenticate_user("custom_admin", "CustomAdmin@123")
    assert admin_user is not None
    assert admin_user["role"] == "ADMIN"

    analyst_user = auth_mgr.authenticate_user("custom_analyst", "CustomAnalyst@123")
    assert analyst_user is not None
    assert analyst_user["role"] == "ANALYST"
