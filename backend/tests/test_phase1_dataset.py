import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.db.database import SessionLocal
from backend.app.models.catalog import Allergen, Dish, Restaurant
from scripts.import_dataset import (
    import_into_db,
    load_csv_dataset,
    load_json_dataset,
    validate_and_reconcile,
)


def test_json_and_csv_reconcile():
    r_json, d_json = load_json_dataset()
    r_csv, d_csv = load_csv_dataset()
    report = validate_and_reconcile(r_json, d_json, r_csv, d_csv)
    assert report["restaurants_count"] == 120
    assert report["dishes_count"] == 3000
    assert report["json_csv_reconciled"] is True
    assert len(report["cities"]) == 6
    assert len(report["closed_restaurants"]) == 9


def test_import_into_sqlite_preserves_all_records():
    report = import_into_db(source="json", reset=True)
    assert report["restaurants_count"] == 120
    assert report["dishes_count"] == 3000

    db = SessionLocal()
    try:
        assert db.query(Restaurant).count() == 120
        assert db.query(Dish).count() == 3000
        assert db.query(Allergen).count() == 7

        r001 = db.query(Restaurant).filter_by(id="R001").first()
        assert r001 is not None
        assert r001.name == "Chaat Hub 1"
        assert r001.city == "Bengaluru"
        assert len(r001.dishes) == 25

        d0001 = db.query(Dish).filter_by(id="D0001").first()
        assert d0001 is not None
        assert d0001.restaurant_id == "R001"
        assert d0001.name == "Mysore Masala Dosa"
        assert d0001.veg_type == "veg"
        assert d0001.jain_friendly is False
        assert d0001.price == 343

        d0003 = db.query(Dish).filter_by(id="D0003").first()
        assert d0003 is not None
        assert d0003.jain_friendly is True
        assert d0003.allergens == ["gluten", "tree_nut"]
    finally:
        db.close()
