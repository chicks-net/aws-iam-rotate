"""shared fixtures: keep boto3 and HOME far away from anything real"""

# pytest fixtures arrive as same-named arguments
# pylint: disable=redefined-outer-name

import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

# rotate_iam.py lives at the repo root, not in a package
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def fake_env(tmp_path, monkeypatch):
    """point HOME at a temp dir and give boto3 throwaway credentials"""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    # boto3 caches credentials on its default session, so start fresh
    # each test or a key set by one test leaks into the next
    monkeypatch.setattr(boto3, "DEFAULT_SESSION", None)
    (tmp_path / ".aws").mkdir()
    return tmp_path


@pytest.fixture
def aws():
    """moto's fake AWS for the duration of one test"""
    with mock_aws():
        yield


@pytest.fixture
def write_credentials(fake_env):
    """returns a helper that writes {profile: (key_id, secret)} to ~/.aws/credentials"""

    def _write(profiles):
        lines = []
        for name, (key_id, secret) in profiles.items():
            lines += [
                f"[{name}]",
                f"aws_access_key_id = {key_id}",
                f"aws_secret_access_key = {secret}",
                "",
            ]
        path = fake_env / ".aws" / "credentials"
        path.write_text("\n".join(lines))
        return path

    return _write
