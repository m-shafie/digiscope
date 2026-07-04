from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _utcnow():
    return datetime.now(timezone.utc)


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    digikala_id = Column(String(64), unique=True, nullable=False, index=True)
    title_fa = Column(Text, nullable=True)
    title_en = Column(Text, nullable=True)
    category = Column(String(255), nullable=True)
    image_url = Column(Text, nullable=True)
    first_seen = Column(DateTime(timezone=True), default=_utcnow)
    last_updated = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    snapshots = relationship("PriceSnapshot", back_populates="product", cascade="all, delete-orphan")
    alerts = relationship("PriceAlert", back_populates="product", cascade="all, delete-orphan")
    reviews = relationship("Review", back_populates="product", cascade="all, delete-orphan")

    @property
    def url(self) -> str:
        return f"https://www.digikala.com/product/dkp-{self.digikala_id}/"


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    price = Column(Integer, nullable=True)
    discounted_price = Column(Integer, nullable=True)
    discount_percent = Column(Float, nullable=True)
    seller = Column(String(255), nullable=True)
    is_available = Column(Boolean, default=True)
    scraped_at = Column(DateTime(timezone=True), default=_utcnow, index=True)

    product = relationship("Product", back_populates="snapshots")


class PriceAlert(Base):
    __tablename__ = "price_alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    target_price = Column(Integer, nullable=False)  # Toman
    is_active = Column(Boolean, default=True)
    triggered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    product = relationship("Product", back_populates="alerts")


class Review(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    rating = Column(Integer, nullable=True)
    title = Column(Text, nullable=True)
    body = Column(Text, nullable=False)
    reviewer = Column(String(255), nullable=True)
    scraped_at = Column(DateTime(timezone=True), default=_utcnow)

    product = relationship("Product", back_populates="reviews")


class SearchQuery(Base):
    __tablename__ = "search_queries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    keyword = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    status = Column(String(32), default="pending")
