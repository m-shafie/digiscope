from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, Text, create_engine
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    digikala_id = Column(String(64), unique=True, nullable=False, index=True)
    title_fa = Column(Text, nullable=True)
    title_en = Column(Text, nullable=True)
    category = Column(String(255), nullable=True)
    image_url = Column(Text, nullable=True)
    first_seen = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_updated = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, nullable=False, index=True)
    price = Column(Integer, nullable=True)
    discounted_price = Column(Integer, nullable=True)
    discount_percent = Column(Float, nullable=True)
    seller = Column(String(255), nullable=True)
    is_available = Column(Boolean, default=True)
    scraped_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class SearchQuery(Base):
    __tablename__ = "search_queries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    keyword = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    status = Column(String(32), default="pending")
