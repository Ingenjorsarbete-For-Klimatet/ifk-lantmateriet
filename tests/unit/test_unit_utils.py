"""Utils unit tests."""

import pytest
from requests.auth import HTTPBasicAuth

from lantmateriet.utils import get_basic_auth


class TestUnitGetBasicAuth:
    """Unit tests of get_basic_auth."""

    def test_unit_get_basic_auth(self, monkeypatch):
        """Unit test of get_basic_auth."""
        monkeypatch.setenv("LANTMATERIET_USER", "user")
        monkeypatch.setenv("LANTMATERIET_PASSWORD", "pass")

        auth = get_basic_auth()

        assert isinstance(auth, HTTPBasicAuth)
        assert auth.username == "user"
        assert auth.password == "pass"  # noqa: S105

    @pytest.mark.parametrize(
        "username, password",
        [
            (None, "pass"),
            ("user", None),
            ("", "pass"),
            ("user", ""),
        ],
    )
    def test_unit_get_basic_auth_missing_credentials(self, monkeypatch, username, password):
        """Unit test of get_basic_auth with missing credentials."""
        monkeypatch.delenv("LANTMATERIET_USER", raising=False)
        monkeypatch.delenv("LANTMATERIET_PASSWORD", raising=False)

        if username is not None:
            monkeypatch.setenv("LANTMATERIET_USER", username)
        if password is not None:
            monkeypatch.setenv("LANTMATERIET_PASSWORD", password)

        with pytest.raises(ValueError):
            get_basic_auth()
