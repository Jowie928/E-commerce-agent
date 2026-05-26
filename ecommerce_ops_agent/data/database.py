from pathlib import Path

from sqlmodel import SQLModel, Session, create_engine

DEFAULT_DB_PATH = Path("data/ecommerce_agent.db")


def create_db_engine(db_path: Path = DEFAULT_DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{db_path}", echo=False)


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    engine = create_db_engine(db_path)
    SQLModel.metadata.create_all(engine)


def get_session(db_path: Path = DEFAULT_DB_PATH) -> Session:
    engine = create_db_engine(db_path)
    return Session(engine)
