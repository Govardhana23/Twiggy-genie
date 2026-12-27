"""Dataset validation, JSON/CSV reconciliation, and SQLite importer for Twiggy Genie."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.db.database import Base, SessionLocal, engine
from backend.app.models.catalog import Allergen, Dish, Restaurant


RAW_DIR = ROOT_DIR / "dataset" / "raw"
PROCESSED_DIR = ROOT_DIR / "dataset" / "processed"


def load_json_dataset(raw_dir: Path = RAW_DIR) -> tuple[list[dict], list[dict]]:
    with open(raw_dir / "restaurants.json", encoding="utf-8") as f:
        restaurants = json.load(f)
    with open(raw_dir / "dishes.json", encoding="utf-8") as f:
        dishes = json.load(f)
    return restaurants, dishes


def load_csv_dataset(raw_dir: Path = RAW_DIR) -> tuple[list[dict], list[dict]]:
    restaurants: list[dict] = []
    with open(raw_dir / "restaurants.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            restaurants.append(
                {
                    "id": row["id"],
                    "name": row["name"],
                    "city": row["city"],
                    "cuisine": row["cuisine"],
                    "description": row["description"],
                    "lat": float(row["lat"]),
                    "lng": float(row["lng"]),
                    "rating": float(row["rating"]),
                    "open_hours": row["open_hours"],
                    "is_open": row["is_open"].strip().lower() == "true",
                    "price_band": int(row["price_band"]),
                }
            )

    dishes: list[dict] = []
    with open(raw_dir / "dishes.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            raw_allergens = row["allergens"].strip()
            allergens = [a.strip().lower() for a in raw_allergens.split(";") if a.strip()] if raw_allergens else []
            dishes.append(
                {
                    "id": row["id"],
                    "restaurant_id": row["restaurant_id"],
                    "name": row["name"],
                    "veg_type": row["veg_type"],
                    "jain_friendly": row["jain_friendly"].strip().lower() == "true",
                    "spice_level": int(row["spice_level"]),
                    "allergens": allergens,
                    "price": int(row["price"]),
                    "prep_minutes": int(row["prep_minutes"]),
                    "rating": float(row["rating"]),
                }
            )
    return restaurants, dishes


def validate_and_reconcile(
    r_json: list[dict],
    d_json: list[dict],
    r_csv: list[dict],
    d_csv: list[dict],
) -> dict:
    assert len(r_json) == 120, f"Expected 120 JSON restaurants, got {len(r_json)}"
    assert len(r_csv) == 120, f"Expected 120 CSV restaurants, got {len(r_csv)}"
    assert len(d_json) == 3000, f"Expected 3000 JSON dishes, got {len(d_json)}"
    assert len(d_csv) == 3000, f"Expected 3000 CSV dishes, got {len(d_csv)}"

    r_json_map = {r["id"]: r for r in r_json}
    r_csv_map = {r["id"]: r for r in r_csv}
    assert set(r_json_map) == set(r_csv_map), "Restaurant IDs differ between JSON and CSV"

    for rid, rj in r_json_map.items():
        rc = r_csv_map[rid]
        for key in ("name", "city", "cuisine", "description", "open_hours", "is_open", "price_band"):
            assert rj[key] == rc[key], f"Mismatch on restaurant {rid}.{key}: {rj[key]!r} != {rc[key]!r}"
        for key in ("lat", "lng", "rating"):
            assert abs(float(rj[key]) - float(rc[key])) < 1e-6, f"Float mismatch on {rid}.{key}"

    d_json_map = {d["id"]: d for d in d_json}
    d_csv_map = {d["id"]: d for d in d_csv}
    assert set(d_json_map) == set(d_csv_map), "Dish IDs differ between JSON and CSV"

    per_restaurant_counts = Counter()
    all_allergens = set()
    for did, dj in d_json_map.items():
        dc = d_csv_map[did]
        assert dj["restaurant_id"] in r_json_map, f"Orphan dish {did} -> {dj['restaurant_id']}"
        per_restaurant_counts[dj["restaurant_id"]] += 1
        assert dj["veg_type"] in {"veg", "egg", "nonveg"}, f"Invalid veg_type on {did}"
        assert 0 <= int(dj["spice_level"]) <= 5, f"Invalid spice_level on {did}"
        assert int(dj["price"]) > 0, f"Invalid price on {did}"
        assert int(dj["prep_minutes"]) > 0, f"Invalid prep_minutes on {did}"
        for key in ("restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "price", "prep_minutes"):
            assert dj[key] == dc[key], f"Mismatch on dish {did}.{key}: {dj[key]!r} != {dc[key]!r}"
        assert sorted(dj["allergens"]) == sorted(dc["allergens"]), f"Allergen mismatch on {did}"
        assert abs(float(dj["rating"]) - float(dc["rating"])) < 1e-6
        all_allergens.update(a.lower() for a in dj["allergens"])

    assert all(per_restaurant_counts[rid] == 25 for rid in r_json_map), "Every restaurant must have 25 dishes"

    return {
        "restaurants_count": len(r_json),
        "dishes_count": len(d_json),
        "cities": sorted({r["city"] for r in r_json}),
        "cuisines": sorted({r["cuisine"] for r in r_json}),
        "allergens": sorted(all_allergens),
        "closed_restaurants": sorted(r["id"] for r in r_json if not r["is_open"]),
        "jain_dishes_count": sum(1 for d in d_json if d["jain_friendly"]),
        "json_csv_reconciled": True,
    }


def import_into_db(source: str = "json", reset: bool = True) -> dict:
    r_json, d_json = load_json_dataset()
    r_csv, d_csv = load_csv_dataset()
    report = validate_and_reconcile(r_json, d_json, r_csv, d_csv)

    restaurants = r_json if source == "json" else r_csv
    dishes = d_json if source == "json" else d_csv

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if reset:
            from backend.app.models.catalog import dish_allergens
            db.execute(dish_allergens.delete())
            db.query(Dish).delete()
            db.query(Restaurant).delete()
            db.query(Allergen).delete()
            db.commit()

        allergen_cache: dict[str, Allergen] = {
            a.name: a for a in db.query(Allergen).all()
        }
        for name in report["allergens"]:
            if name not in allergen_cache:
                obj = Allergen(name=name)
                db.add(obj)
                db.flush()
                allergen_cache[name] = obj

        for r in restaurants:
            db.merge(
                Restaurant(
                    id=r["id"],
                    name=r["name"],
                    city=r["city"],
                    cuisine=r["cuisine"],
                    description=r["description"],
                    lat=float(r["lat"]),
                    lng=float(r["lng"]),
                    rating=float(r["rating"]),
                    open_hours=r["open_hours"],
                    is_open=bool(r["is_open"]),
                    price_band=int(r["price_band"]),
                )
            )
        db.flush()

        for d in dishes:
            dish_obj = Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=d["veg_type"],
                jain_friendly=bool(d["jain_friendly"]),
                spice_level=int(d["spice_level"]),
                price=int(d["price"]),
                prep_minutes=int(d["prep_minutes"]),
                rating=float(d["rating"]),
            )
            dish_obj.allergen_objects = [allergen_cache[a.lower()] for a in d["allergens"]]
            db.merge(dish_obj)

        db.commit()
    finally:
        db.close()

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    report["source_used"] = source
    with open(PROCESSED_DIR / "import_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate and import Twiggy Genie dataset.")
    parser.add_argument("--source", choices=["json", "csv"], default="json")
    parser.add_argument("--no-reset", action="store_true")
    args = parser.parse_args()
    summary = import_into_db(source=args.source, reset=not args.no_reset)
    print(json.dumps(summary, indent=2))
