"""Tests for PostgreSQL configuration parsing and connection checking."""

import unittest
from unittest.mock import MagicMock, patch

import psycopg

from db import build_connection_params, check_connection


class TestDatabaseConfig(unittest.TestCase):
    def test_reads_separate_url_username_and_password(self) -> None:
        params = build_connection_params(
            {
                "DB_URL": "postgresql://db.example.com:5433/college_cms",
                "DB_USER": "cms_admin",
                "DB_PASSWORD": "p@ss:word#1",
            }
        )
        self.assertEqual(
            params,
            {
                "host": "db.example.com",
                "port": 5433,
                "dbname": "college_cms",
                "user": "cms_admin",
                "password": "p@ss:word#1",
            },
        )

    def test_accepts_host_port_without_scheme_and_query_sslmode(self) -> None:
        params = build_connection_params(
            {
                "DB_URL": "localhost:5432/cms?sslmode=require",
                "DB_USER": "postgres",
                "DB_PASSWORD": "secret",
            }
        )
        self.assertEqual(params["host"], "localhost")
        self.assertEqual(params["port"], 5432)
        self.assertEqual(params["dbname"], "cms")
        self.assertEqual(params["sslmode"], "require")

    def test_reads_embedded_credentials_from_database_url(self) -> None:
        params = build_connection_params(
            {
                "DATABASE_URL": "postgres://alice:p%40ss@127.0.0.1:5432/cms",
            }
        )
        self.assertEqual(params["user"], "alice")
        self.assertEqual(params["password"], "p@ss")

    def test_missing_fields_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            build_connection_params({})
        with self.assertRaises(ValueError):
            build_connection_params({"DB_URL": "postgresql://localhost/cms", "DB_USER": "postgres"})
        with self.assertRaises(ValueError):
            build_connection_params({"DB_URL": "postgresql://localhost/cms", "DB_PASSWORD": "secret"})

    def test_check_connection_success(self) -> None:
        mock_cursor = MagicMock()
        mock_conn = MagicMock()
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        with (
            patch("db.load_env"),
            patch.dict(
                "os.environ",
                {
                    "DB_URL": "postgresql://localhost:5432/cms",
                    "DB_USER": "postgres",
                    "DB_PASSWORD": "secret",
                },
                clear=True,
            ),
            patch("db.psycopg.connect", return_value=mock_conn) as mock_connect,
        ):
            ok, msg = check_connection()

        self.assertTrue(ok)
        self.assertEqual(msg, "Connected (localhost:5432/cms)")
        mock_connect.assert_called_once()
        mock_cursor.execute.assert_called_once_with("SELECT 1")

    def test_check_connection_failure_hides_password(self) -> None:
        with (
            patch("db.load_env"),
            patch.dict(
                "os.environ",
                {
                    "DB_URL": "postgresql://localhost:5432/cms",
                    "DB_USER": "postgres",
                    "DB_PASSWORD": "super-secret-value",
                },
                clear=True,
            ),
            patch("db.psycopg.connect", side_effect=psycopg.OperationalError("connection refused")),
        ):
            ok, msg = check_connection()

        self.assertFalse(ok)
        self.assertIn("Connection failed (localhost:5432/cms)", msg)
        self.assertNotIn("super-secret-value", msg)


if __name__ == "__main__":
    unittest.main()
