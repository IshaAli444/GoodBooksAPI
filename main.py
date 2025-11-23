# app/main.py
from fastapi import FastAPI, Request, HTTPException, Depends
from pydantic import BaseModel, Field
from pymongo import MongoClient
import os, time, json
from dotenv import load_dotenv

load_dotenv()
MONGO_URI = os.getenv("MONGO_URI", "mongodb://mongo:27017")
DB_NAME = os.getenv("DB_NAME", "goodbooks")
API_KEY = os.getenv("API_KEY", "dev-key")

client = MongoClient(MONGO_URI)
db = client[DB_NAME]

app = FastAPI(title="GoodBooks API (MongoDB)")

# Logging middleware
@app.middleware("http")
async def log_requests(request: Request, call_next):
    t0 = time.time()
    resp = await call_next(request)
    t_ms = int((time.time()-t0)*1000)
    log = {
        "route": request.url.path,
        "params": dict(request.query_params),
        "status": resp.status_code,
        "latency_ms": t_ms,
        "client_ip": request.client.host,
        "ts": time.time()
    }
    print(json.dumps(log))  # JSONL
    return resp

def require_key(request: Request):
    if request.headers.get("x-api-key") != API_KEY:
        raise HTTPException(status_code=401, detail="invalid api key")

# Pydantic models
class RatingIn(BaseModel):
    user_id: int
    book_id: int
    rating: int = Field(ge=1, le=5)

# Example endpoint: list books (basic)
from fastapi import Query
@app.get("/books")
def list_books(q: str | None = None,
               tag: str | None = None,
               min_avg: float | None = None,
               year_from: int | None = None, year_to: int | None = None,
               sort: str = Query("avg", pattern="^(avg|ratings_count|year|title)$"),
               order: str = Query("desc", pattern="^(asc|desc)$"),
               page: int = 1, page_size: int = Query(20, le=100)):
    filt = {}
    if q:
        filt["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"authors": {"$regex": q, "$options": "i"}}
        ]
    if min_avg is not None:
        filt["average_rating"] = {"$gte": float(min_avg)}
    year_clause = {}
    if year_from is not None: year_clause["$gte"] = year_from
    if year_to is not None: year_clause["$lte"] = year_to
    if year_clause: filt["original_publication_year"] = year_clause

    sort_map = {"avg":"average_rating","ratings_count":"ratings_count","year":"original_publication_year","title":"title"}
    direction = -1 if order=="desc" else 1
    total = db.books.count_documents(filt)
    cursor = db.books.find(filt).sort([(sort_map[sort], direction)]).skip((page-1)*page_size).limit(page_size)
    items = []
    for d in cursor:
        d.pop("_id", None)
        items.append(d)
    return {"items": items, "page": page, "page_size": page_size, "total": total}

# POST ratings (protected)
@app.post("/ratings", dependencies=[Depends(require_key)])
def upsert_rating(r: RatingIn):
    res = db.ratings.update_one({"user_id": r.user_id, "book_id": r.book_id}, {"$set": r.dict()}, upsert=True)
    status = 201 if res.upserted_id else 200
    return {"status": status, "upserted": bool(res.upserted_id), "matched": res.matched_count}

@app.get("/books/{book_id}")
def get_book(book_id: int):
    doc = db.books.find_one({"book_id": book_id}, {"_id":0})
    if not doc: raise HTTPException(404, "book not found")
    return doc

@app.get("/books/{book_id}/tags")
def book_tags(book_id:int):
    book = db.books.find_one({"book_id": book_id})
    if not book: raise HTTPException(404)
    gid = book["goodreads_book_id"]
    pipeline = [
        {"$match":{"goodreads_book_id": gid}},
        {"$lookup":{"from":"tags","localField":"tag_id","foreignField":"tag_id","as":"tag"}},
        {"$unwind":"$tag"},
        {"$project":{"_id":0,"tag_id":1,"tag_name":"$tag.tag_name","count":1}}
    ]
    res = list(db.book_tags.aggregate(pipeline))
    return res
@app.get("/books/{book_id}/ratings/summary")
def ratings_summary(book_id:int):
    pipeline = [
        {"$match":{"book_id":book_id}},
        {"$group":{"_id":"$rating","count":{"$sum":1}}},
        {"$sort":{"_id":1}}
    ]
    counts = {r["_id"]: r["count"] for r in db.ratings.aggregate(pipeline)}
    total = sum(counts.values())
    avg = None
    if total:
        avg = sum(r*counts.get(r,0) for r in counts)/total
    histogram = {str(i): counts.get(i,0) for i in range(1,6)}
    return {"avg": avg, "count": total, "histogram": histogram}

@app.get("/healthz")
def health():
    try:
        client.admin.command("ping")
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=503, detail="mongo unreachable")
