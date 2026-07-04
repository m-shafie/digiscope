from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from config.settings import POSTGRES_DSN
from src.utils.logger import logger

engine = create_engine(POSTGRES_DSN, pool_size=5, max_overflow=10, pool_pre_ping=True)
SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine)


def init_db() -> None:
    from src.database.models import Base

    Base.metadata.create_all(bind=engine)
    logger.info("database tables created/verified")


def get_session() -> Session:
    return SessionLocal()
