"""Compatibility entry point for local development and existing integrations."""

from backend.app import create_app
from backend.database import init_db

__all__ = ["create_app", "init_db"]


if __name__ == "__main__":
    create_app().run(debug=True)
