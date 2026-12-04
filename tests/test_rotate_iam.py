"""tests for rotate_iam.py, with moto standing in for IAM"""

import configparser
from types import SimpleNamespace

import boto3
import pytest

import rotate_iam

USER = "alice"


def make_user(tags=None):
    """create the IAM user moto will treat as the caller"""
    iam = boto3.client("iam")
    iam.create_user(UserName=USER, Tags=tags or [])
    return iam


def login_as(monkeypatch, key):
    """make boto3 sign requests with this key, so moto's GetUser
    (with no UserName) resolves to the key's owner like real IAM does"""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", key["AccessKeyId"])
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", key["SecretAccessKey"])
    monkeypatch.setattr(boto3, "DEFAULT_SESSION", None)


# --- credentials file helpers ---------------------------------------------


def test_credentials_filename(fake_env):
    assert rotate_iam.credentials_filename() == f"{fake_env}/.aws/credentials"


def test_credentials_backup_filename(fake_env):
    assert (
        rotate_iam.credentials_backup_filename() == f"{fake_env}/.aws/credentials.bak"
    )


def test_backup_and_read_credentials(write_credentials):
    path = write_credentials({"default": ("AKIAOLD", "oldsecret")})
    rotate_iam.backup_credentials()

    backup = path.with_name("credentials.bak")
    assert backup.read_text() == path.read_text()

    creds = rotate_iam.read_credentials()
    assert creds.sections() == ["default"]
    assert creds["default"]["aws_access_key_id"] == "AKIAOLD"


# --- print_tags ------------------------------------------------------------


def test_print_tags_empty():
    assert rotate_iam.print_tags(SimpleNamespace(tags=[])) == ""


def test_print_tags_none():
    # boto3 returns None for a user with no tags at all
    assert rotate_iam.print_tags(SimpleNamespace(tags=None)) == ""


def test_print_tags_trims_trailing_space():
    user = SimpleNamespace(
        tags=[
            {"Key": "team", "Value": "ops"},
            {"Key": "env", "Value": "prod"},
        ]
    )
    assert rotate_iam.print_tags(user) == "team=ops env=prod"


# --- key listing -------------------------------------------------------------


def test_get_keylist(aws):  # pylint: disable=unused-argument
    iam = make_user()
    key = iam.create_access_key(UserName=USER)["AccessKey"]

    keys = rotate_iam.get_keylist(USER)
    assert [k["AccessKeyId"] for k in keys] == [key["AccessKeyId"]]


def test_print_keylist_matches_profile(aws, capsys):  # pylint: disable=unused-argument
    iam = make_user()
    key = iam.create_access_key(UserName=USER)["AccessKey"]

    profile = rotate_iam.print_keylist(USER, {key["AccessKeyId"]: "work"})

    assert profile == "work"
    out = capsys.readouterr().out
    assert "You have 1 key(s) in IAM for alice" in out
    assert "matches profile work" in out
    assert "used never" in out


def test_print_keylist_no_matching_profile(
    aws, capsys
):  # pylint: disable=unused-argument
    iam = make_user()
    iam.create_access_key(UserName=USER)

    assert rotate_iam.print_keylist(USER, {}) is None
    assert "matches profile none" in capsys.readouterr().out


def test_print_keylist_shows_last_used(
    aws, monkeypatch, capsys
):  # pylint: disable=unused-argument
    iam = make_user()
    key = iam.create_access_key(UserName=USER)["AccessKey"]

    real_client = boto3.client

    def client(name, *args, **kwargs):
        wrapped = real_client(name, *args, **kwargs)
        wrapped.get_access_key_last_used = lambda **_: {
            "AccessKeyLastUsed": {"LastUsedDate": "2026-01-01", "ServiceName": "s3"}
        }
        return wrapped

    monkeypatch.setattr(rotate_iam.boto3, "client", client)
    rotate_iam.print_keylist(USER, {key["AccessKeyId"]: "default"})

    assert "used on 2026-01-01 for s3" in capsys.readouterr().out


def test_print_keylist_no_keys_raises(aws):  # pylint: disable=unused-argument
    make_user()
    with pytest.raises(Exception, match="has no keys"):
        rotate_iam.print_keylist(USER, {})


# --- validate_keypair --------------------------------------------------------


def test_validate_keypair_active(aws, capsys):  # pylint: disable=unused-argument
    iam = make_user()
    key = iam.create_access_key(UserName=USER)["AccessKey"]

    rotate_iam.validate_keypair(USER, SimpleNamespace(id=key["AccessKeyId"]))
    assert "Your key looks ok." in capsys.readouterr().out


def test_validate_keypair_inactive(aws, capsys):  # pylint: disable=unused-argument
    iam = make_user()
    key = iam.create_access_key(UserName=USER)["AccessKey"]
    iam.update_access_key(
        UserName=USER, AccessKeyId=key["AccessKeyId"], Status="Inactive"
    )

    rotate_iam.validate_keypair(USER, SimpleNamespace(id=key["AccessKeyId"]))
    assert "Your key looks problematic: Inactive." in capsys.readouterr().out


def test_validate_keypair_missing(aws, capsys):  # pylint: disable=unused-argument
    make_user()

    rotate_iam.validate_keypair(USER, SimpleNamespace(id="AKIANOPE"))
    assert "Your key looks problematic: missing." in capsys.readouterr().out


# --- rotate_key, end to end ----------------------------------------------------


def test_rotate_key_happy_path(
    aws, monkeypatch, write_credentials, capsys
):  # pylint: disable=unused-argument
    iam = make_user(tags=[{"Key": "team", "Value": "ops"}])
    old = iam.create_access_key(UserName=USER)["AccessKey"]
    login_as(monkeypatch, old)
    path = write_credentials(
        {
            "default": (old["AccessKeyId"], old["SecretAccessKey"]),
            "other": ("AKIAOTHER", "othersecret"),
        }
    )
    before = path.read_text()

    rotate_iam.rotate_key()

    out = capsys.readouterr().out
    assert "Welcome, alice. (team=ops)" in out
    assert "You have 2 creds" in out
    assert "Your key looks ok." in out
    assert "rewritten" in out

    # original file preserved as the backup
    assert path.with_name("credentials.bak").read_text() == before

    creds = configparser.ConfigParser()
    creds.read(path)
    new_id = creds["default"]["aws_access_key_id"]
    assert new_id != old["AccessKeyId"]
    assert creds["default"]["aws_secret_access_key"] != old["SecretAccessKey"]
    # profiles we weren't rotating are untouched
    assert creds["other"]["aws_access_key_id"] == "AKIAOTHER"

    # the new key really exists in IAM, and the old one is still there
    # since deactivation isn't implemented yet
    ids = {
        k["AccessKeyId"]
        for k in iam.list_access_keys(UserName=USER)["AccessKeyMetadata"]
    }
    assert ids == {old["AccessKeyId"], new_id}


def test_rotate_key_refuses_multiple_keys(
    aws, monkeypatch, write_credentials, capsys
):  # pylint: disable=unused-argument
    iam = make_user()
    first = iam.create_access_key(UserName=USER)["AccessKey"]
    iam.create_access_key(UserName=USER)
    login_as(monkeypatch, first)
    path = write_credentials(
        {"default": (first["AccessKeyId"], first["SecretAccessKey"])}
    )
    before = path.read_text()

    rotate_iam.rotate_key()

    assert "Not handling more than one key yet" in capsys.readouterr().out
    assert path.read_text() == before
    assert not path.with_name("credentials.bak").exists()


def test_rotate_key_no_keys(
    aws, monkeypatch, write_credentials, capsys
):  # pylint: disable=unused-argument
    make_user()
    # rotate_key can't sign as a user with no keys under moto, so pin the
    # caller lookup to our user and let the key listing come back empty
    monkeypatch.setattr(rotate_iam, "get_keylist", lambda user: [])
    real_resource = boto3.resource

    def resource(name, *args, **kwargs):
        res = real_resource(name, *args, **kwargs)
        res.CurrentUser = lambda: SimpleNamespace(user_name=USER)
        return res

    monkeypatch.setattr(rotate_iam.boto3, "resource", resource)
    write_credentials({"default": ("AKIAOLD", "oldsecret")})

    rotate_iam.rotate_key()

    assert "IAM user alice has no keys!" in capsys.readouterr().out
