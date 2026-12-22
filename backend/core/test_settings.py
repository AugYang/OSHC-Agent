"""Use an isolated MySQL schema and optional dedicated test account."""
import os

from .settings import *  # noqa: F403

database = DATABASES["default"]
database["USER"] = os.getenv("MYSQL_TEST_USER", database["USER"])
database["PASSWORD"] = os.getenv("MYSQL_TEST_PASSWORD", database["PASSWORD"])
database["TEST"] = {"NAME": "test_" + database["NAME"], "CHARSET": "utf8mb4"}
if not os.getenv("DEMO_PASSWORD"):
    import secrets

    os.environ["DEMO_PASSWORD"] = secrets.token_urlsafe(24)
