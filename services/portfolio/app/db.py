from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_size=5, max_overflow=5, pool_pre_ping=True) #rappresenta il componente SQLAlchemy che gestisce le connessioni al database. 
SessionLocal = sessionmaker(engine, expire_on_commit=False) #Una sessione rappresenta il contesto attraverso cui esegui le operazioni sul database.