# ingest/ingest.py
import os
import pandas as pd
from pymongo import MongoClient, UpdateOne
from dotenv import load_dotenv

load_dotenv()
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("DB_NAME", "goodbooks")
SAMPLE = os.getenv("SAMPLE_MODE", "true").lower() in ("1","true","yes")
BASE = os.getenv("CSV_BASE", "https://raw.githubusercontent.com/zygmuntz/goodbooks-10k/master/samples")

client = MongoClient(MONGO_URI)
db = client[DB_NAME]

def upsert_books():
    url = f"{BASE}/books.csv"
    df = pd.read_csv(url)
    df = df.fillna("")  # avoid NaNs
    ops = []
    for _, row in df.iterrows():
        doc = {
            "book_id": int(row["book_id"]),
            "goodreads_book_id": int(row["goodreads_book_id"]),
            "title": str(row["title"]),
            "authors": str(row["authors"]),
            "original_publication_year": int(row["original_publication_year"]) if row["original_publication_year"]!="" else None,
            "average_rating": float(row["average_rating"]) if row["average_rating"]!="" else None,
            "ratings_count": int(row["ratings_count"]) if row["ratings_count"]!="" else None,
            "image_url": row.get("image_url",""),
            "small_image_url": row.get("small_image_url",""),
        }
        ops.append(UpdateOne({"book_id": doc["book_id"]}, {"$set": doc}, upsert=True))
    if ops:
        res = db.books.bulk_write(ops)
        print("books upserted:", res.upserted_count, "modified:", res.modified_count)

def upsert_simple_collection(filename, coll_name, key_field, converters=None):
    url = f"{BASE}/{filename}"
    df = pd.read_csv(url)
    df = df.fillna("")
    ops = []
    for _, row in df.iterrows():
        doc = {k: (int(row[k]) if converters and converters.get(k)=="int" else row[k]) for k in df.columns}
        key = {key_field: doc[key_field]}
        ops.append(UpdateOne(key, {"$set": doc}, upsert=True))
    if ops:
        db[coll_name].bulk_write(ops)
        print(f"{coll_name} done, {len(ops)}")

if __name__ == "__main__":
    upsert_books()
    upsert_simple_collection("ratings.csv","ratings","_id")  # adjust depending on CSV schema
    upsert_simple_collection("tags.csv","tags","tag_id")
    upsert_simple_collection("book_tags.csv","book_tags","id")
    upsert_simple_collection("to_read.csv","to_read","_id")

# create_indexes.py
db = client[DB_NAME]
db.books.create_index([("title", "text"), ("authors", "text")])
db.books.create_index([("average_rating", -1)])
db.books.create_index([("book_id", 1)], unique=True)
db.ratings.create_index([("book_id", 1)])
db.ratings.create_index([("user_id", 1), ("book_id", 1)], unique=True)
db.tags.create_index([("tag_id", 1)], unique=True)
db.tags.create_index([("tag_name", 1)])
db.book_tags.create_index([("tag_id", 1)])
db.book_tags.create_index([("goodreads_book_id", 1)])
db.to_read.create_index([("user_id", 1), ("book_id", 1)], unique=True)
