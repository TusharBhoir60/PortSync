import pytest
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.database import get_engine
from app.main import app


@pytest.fixture
def db_session() -> Session:
    connection = get_engine().connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def override_db(db_session: Session):
    def provide_session():
        yield db_session

    app.dependency_overrides[get_db] = provide_session
    try:
        yield db_session
    finally:
        app.dependency_overrides.pop(get_db, None)
