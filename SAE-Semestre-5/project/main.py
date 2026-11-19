from app.app import App
from data.db import connect


def main() -> None:
    database = connect()
    try:
        App().run()
    finally:
        database.close()


if __name__ == "__main__":
    main()