from datetime import datetime, timezone
import json
from sqlalchemy import Column, DateTime, Float, Integer, String, Text

from backend.app.db.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String(64), primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    diet = Column(String(16), nullable=False, default="veg")  # veg | egg | nonveg | jain
    allergens_json = Column(Text, nullable=False, default="[]")
    city = Column(String(64), nullable=False, default="Bengaluru")
    address = Column(Text, nullable=False, default="Indiranagar, Bengaluru")
    lat = Column(Float, nullable=False, default=12.9716)
    lng = Column(Float, nullable=False, default=77.5946)
    budget = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    @property
    def allergens(self) -> list[str]:
        try:
            data = json.loads(self.allergens_json or "[]")
            return [str(x).strip().lower() for x in data if str(x).strip()]
        except Exception:
            return []

    @allergens.setter
    def allergens(self, value: list[str]) -> None:
        cleaned = sorted({str(x).strip().lower() for x in (value or []) if str(x).strip()})
        self.allergens_json = json.dumps(cleaned)
