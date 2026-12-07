"""Apply Alembic migrations. Used by the API container before it starts serving."""

from alembic import command
from alembic.config import Config


def main() -> None:
    command.upgrade(Config("alembic.ini"), "head")


if __name__ == "__main__":
    main()
