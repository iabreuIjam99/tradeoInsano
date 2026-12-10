from sqlalchemy import BigInteger, Column, Date, Float, String

from app.core.db import Base


class Bar(Base):
    __tablename__ = "bars"

    symbol = Column(String(20), primary_key=True)
    date = Column(Date, primary_key=True)
    open = Column(Float)
    high = Column(Float)
    low = Column(Float)
    close = Column(Float, nullable=False)
    volume = Column(BigInteger, default=0)
    source = Column(String(20), default="yahoo")
