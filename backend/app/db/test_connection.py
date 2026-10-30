
from sqlalchemy import text

from backend.app.db.database import engine


def test_connection():
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT current_database(), current_user")
            )

            database, user = result.one()

            print("Connexion PostgreSQL réussie !")
            print("Base de données :", database)
            print("Utilisateur :", user)

    except Exception as error:
        print("Erreur de connexion PostgreSQL :")
        print(error)
        raise


if __name__ == "__main__":
    test_connection()
