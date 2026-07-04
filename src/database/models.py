from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _utcnow():
    return datetime.now(timezone.utc)


collection_products = Table(
    "collection_products",
    Base.metadata,
    Column("collection_id", Integer, ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True),
    Column("product_id", Integer, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
)

search_results = Table(
    "search_results",
    Base.metadata,
    Column("query_id", Integer, ForeignKey("search_queries.id", ondelete="CASCADE"), primary_key=True),
    Column("product_id", Integer, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
)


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
    offers = relationship("SellerOffer", back_populates="product", cascade="all, delete-orphan")
    collections = relationship("Collection", secondary=collection_products, back_populates="products")
    queries = relationship("SearchQuery", secondary=search_results, back_populates="products")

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


class SellerOffer(Base):
    """Latest set of competing seller offers for a product (replaced on each scrape)."""

    __tablename__ = "seller_offers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    seller = Column(String(255), nullable=True)
    seller_rating = Column(Float, nullable=True)
    warranty = Column(String(255), nullable=True)
    price = Column(Integer, nullable=True)
    discounted_price = Column(Integer, nullable=True)
    discount_percent = Column(Float, nullable=True)
    scraped_at = Column(DateTime(timezone=True), default=_utcnow)

    product = relationship("Product", back_populates="offers")


class PriceAlert(Base):
    __tablename__ = "price_alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False, index=True)
    target_price = Column(Integer, nullable=False)  # Toman
    is_active = Column(Boolean, default=True)
    dismissed = Column(Boolean, default=False)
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


class Collection(Base):
    """User-created folder for organizing products."""

    __tablename__ = "collections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    products = relationship("Product", secondary=collection_products, back_populates="collections")


class SearchQuery(Base):
    __tablename__ = "search_queries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    keyword = Column(String(512), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    status = Column(String(32), default="pending")
    total_results = Column(Integer, nullable=True)

    products = relationship("Product", secondary=search_results, back_populates="queries")
