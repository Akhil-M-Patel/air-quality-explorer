"""
Automated Unit Tests for Session Management & Role-Based Access Control (RBAC)
Tests session token generation, persistence, expiration validation,
logout invalidation, and role capability permissions (ADMIN vs ANALYST).
Strictly PostgreSQL-compliant; zero SQLite fallback.
"""

import pytest
from datetime import datetime, timezone, timedelta
import pandas as pd
from src.auth import AuthManager, is_authorized, PAGE_PERMISSIONS, ACTION_PERMISSIONS
from tests.mock_db_helper import MockDatabaseManager


@pytest.fixture
def mock_db():
    return MockDatabaseManager()


@pytest.fixture
def auth_mgr(mock_db):
    return AuthManager(db_manager=mock_db)


@pytest.fixture
def seeded_users(auth_mgr, mock_db):
    """Seeds one ADMIN and one ANALYST user into the mock database."""
    auth_mgr.create_user("admin_user", "admin@airlens.local", "AdminPass@123", "ADMIN")
    auth_mgr.create_user("analyst_user", "analyst@airlens.local", "AnalystPass@123", "ANALYST")
    admin_id = next(u["user_id"] for u in mock_db.users.values() if u["username"] == "admin_user")
    analyst_id = next(u["user_id"] for u in mock_db.users.values() if u["username"] == "analyst_user")
    return {"admin_id": admin_id, "analyst_id": analyst_id}


# =============================================================================
# 1. SESSION TOKEN GENERATION & ENTROPY TESTS (4 tests)
# =============================================================================

def test_create_session_token_entropy(auth_mgr, seeded_users):
    """Test that create_session returns a 64-character high-entropy hex token."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8)
    assert isinstance(session_id, str)
    assert len(session_id) == 64
    # Verifies hexadecimal composition
    int(session_id, 16)


def test_create_session_uniqueness(auth_mgr, seeded_users):
    """Test that multiple sessions for same user have unique, distinct tokens."""
    tokens = [auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8) for _ in range(50)]
    assert len(set(tokens)) == 50


def test_create_session_timestamps(auth_mgr, seeded_users, mock_db):
    """Test that session records correct created_at and expires_at timestamps."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8)
    s_record = mock_db.sessions[session_id]
    delta = s_record["expires_at"] - s_record["created_at"]
    assert abs(delta.total_seconds() - 8 * 3600) < 5


def test_create_session_custom_duration(auth_mgr, seeded_users, mock_db):
    """Test custom duration parameter calculation."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=24)
    s_record = mock_db.sessions[session_id]
    delta = s_record["expires_at"] - s_record["created_at"]
    assert abs(delta.total_seconds() - 24 * 3600) < 5


# =============================================================================
# 2. SESSION PERSISTENCE & RETRIEVAL TESTS (4 tests)
# =============================================================================

def test_validate_session_active_admin(auth_mgr, seeded_users):
    """Test validating an active admin session retrieves user details and role."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8)
    session_data = auth_mgr.validate_session(session_id)

    assert session_data is not None
    assert session_data["user_id"] == seeded_users["admin_id"]
    assert session_data["username"] == "admin_user"
    assert session_data["role"] == "ADMIN"
    assert "password_hash" not in session_data


def test_validate_session_active_analyst(auth_mgr, seeded_users):
    """Test validating an active analyst session."""
    session_id = auth_mgr.create_session(seeded_users["analyst_id"], duration_hours=8)
    session_data = auth_mgr.validate_session(session_id)

    assert session_data is not None
    assert session_data["role"] == "ANALYST"


def test_validate_session_nonexistent(auth_mgr):
    """Test validating a non-existent session ID returns None."""
    assert auth_mgr.validate_session("unknown-session-token-000") is None


def test_validate_session_malformed_inputs(auth_mgr):
    """Test that empty or malformed session tokens return None without throwing."""
    assert auth_mgr.validate_session("") is None
    assert auth_mgr.validate_session(None) is None
    assert auth_mgr.validate_session("'; DROP TABLE user_sessions; --") is None


# =============================================================================
# 3. SESSION EXPIRATION LOGIC TESTS (2 tests)
# =============================================================================

def test_validate_session_expired(auth_mgr, seeded_users, mock_db):
    """Test that expired sessions are rejected."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8)
    # Manually expire session
    mock_db.sessions[session_id]["expires_at"] = datetime.now(timezone.utc) - timedelta(hours=1)

    assert auth_mgr.validate_session(session_id) is None


def test_session_boundary_expiration(auth_mgr, seeded_users, mock_db):
    """Test boundary precision around expiration timestamp."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8)

    # 5 seconds before expiration -> Valid
    mock_db.sessions[session_id]["expires_at"] = datetime.now(timezone.utc) + timedelta(seconds=5)
    assert auth_mgr.validate_session(session_id) is not None

    # 5 seconds after expiration -> Invalid
    mock_db.sessions[session_id]["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=5)
    assert auth_mgr.validate_session(session_id) is None


# =============================================================================
# 4. SESSION INVALIDATION (LOGOUT) TESTS (2 tests)
# =============================================================================

def test_invalidate_session_logout(auth_mgr, seeded_users):
    """Test that invalidating a session successfully logs out the user."""
    session_id = auth_mgr.create_session(seeded_users["admin_id"], duration_hours=8)
    assert auth_mgr.validate_session(session_id) is not None

    assert auth_mgr.invalidate_session(session_id) is True
    assert auth_mgr.validate_session(session_id) is None


def test_invalidate_nonexistent_session(auth_mgr):
    """Test that invalidating non-existent session returns False safely."""
    assert auth_mgr.invalidate_session("unknown-session-123") is False


# =============================================================================
# 5. ROLE-BASED ACCESS CONTROL (RBAC) CAPABILITY TESTS (4 tests)
# =============================================================================

def test_rbac_admin_page_permissions():
    """Test that ADMIN role can access all 7 dashboard pages."""
    admin_pages = [
        "Executive Overview",
        "Spatial/Temporal Analysis",
        "Exceedance Patterns",
        "Weather Correlation",
        "Station Inspector",
        "Data Pipeline Operations",
        "User Administration"
    ]
    for page in admin_pages:
        assert is_authorized("ADMIN", page) is True


def test_rbac_analyst_page_permissions():
    """
    Test that ANALYST role can access analytical views but is STRICTLY BLOCKED
    from Data Pipeline Operations and User Administration.
    """
    allowed_pages = [
        "Executive Overview",
        "Spatial/Temporal Analysis",
        "Exceedance Patterns",
        "Weather Correlation",
        "Station Inspector"
    ]
    for page in allowed_pages:
        assert is_authorized("ANALYST", page) is True

    restricted_pages = [
        "Data Pipeline Operations",
        "User Administration"
    ]
    for page in restricted_pages:
        assert is_authorized("ANALYST", page) is False


def test_rbac_action_capabilities():
    """Test action permission matrix for ADMIN, ANALYST, and unknown roles."""
    # Admin actions
    assert is_authorized("ADMIN", "manage_users") is True
    assert is_authorized("ADMIN", "trigger_pipeline") is True
    assert is_authorized("ADMIN", "download_reports") is True
    assert is_authorized("ADMIN", "view_dashboard") is True
    assert is_authorized("ADMIN", "apply_filters") is True

    # Analyst actions
    assert is_authorized("ANALYST", "download_reports") is True
    assert is_authorized("ANALYST", "view_dashboard") is True
    assert is_authorized("ANALYST", "apply_filters") is True
    assert is_authorized("ANALYST", "manage_users") is False
    assert is_authorized("ANALYST", "trigger_pipeline") is False

    # Invalid / unknown roles default deny
    for bad_role in ["GUEST", "OPERATOR", "", None, "UNKNOWN"]:
        assert is_authorized(bad_role, "Executive Overview") is False
        assert is_authorized(bad_role, "User Administration") is False
        assert is_authorized(bad_role, "trigger_pipeline") is False


def test_rbac_deactivated_user_active_session_revocation(auth_mgr, seeded_users):
    """
    Test that when an account is deactivated by an admin, existing active sessions
    are immediately revoked upon next validation.
    """
    session_id = auth_mgr.create_session(seeded_users["analyst_id"], duration_hours=8)
    assert auth_mgr.validate_session(session_id) is not None

    # Admin deactivates analyst user
    assert auth_mgr.deactivate_user(seeded_users["analyst_id"]) is True

    # Session must now be rejected
    assert auth_mgr.validate_session(session_id) is None
