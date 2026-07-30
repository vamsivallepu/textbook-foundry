from textbook_pipeline.factory import _database_url_from_secret


def test_database_url_from_secret_uses_tls_and_escapes_credentials() -> None:
    url = _database_url_from_secret(
        {
            "username": "textbook_admin",
            "password": "a password/with:symbols",
            "host": "database.example.com",
            "port": 5432,
            "dbname": "textbook",
        }
    )

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "textbook_admin"
    assert url.password == "a password/with:symbols"
    assert url.database == "textbook"
    assert url.query == {"sslmode": "require"}
