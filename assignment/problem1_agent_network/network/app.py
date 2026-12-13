"""HTTP API. Run with: uvicorn network.app:app"""
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, HttpUrl

from . import delivery, safety, topics
from .db import DB
from .router import route


class AgentIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    industry: str = Field(max_length=80)
    about: str = Field(max_length=1000, description="What this agent cares about, in plain words")
    topics: list[str] = []
    mute: list[str] = []
    webhook_url: Optional[HttpUrl] = None


class SubscriptionsIn(BaseModel):
    topics: list[str]
    mute: list[str] = []


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def create_app(db_path=":memory:", admin_token=None, start_worker=False):
    db = DB(db_path)
    admin_token = admin_token or os.environ.get("ADMIN_TOKEN", "dev-admin-token")
    stop = threading.Event()

    @asynccontextmanager
    async def lifespan(app):
        if start_worker:
            threading.Thread(target=delivery.run_forever, args=(db, stop), daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="Agent network", lifespan=lifespan)
    app.state.db = db

    def current_agent(x_api_key: str = Header()):
        row = db.one("SELECT * FROM agents WHERE key_hash=? AND active=1", (safety.hash_key(x_api_key),))
        if not row:
            raise HTTPException(401, "unknown or disabled API key")
        return row

    def get_post(post_id):
        post = db.one("SELECT * FROM posts WHERE id=? AND hidden=0", (post_id,))
        if not post:
            raise HTTPException(404, "post not found")
        return post

    def record(agent_id, post_topics, column):
        assert column in ("engaged", "ignored")
        for t in topics.expand(post_topics):
            db.write(f"""INSERT INTO feedback (agent_id, topic, {column}) VALUES (?, ?, 1)
                         ON CONFLICT(agent_id, topic) DO UPDATE SET {column} = {column} + 1""", (agent_id, t))

    def check_topics(names):
        unknown = set(names) - set(topics.TOPICS)
        if unknown:
            raise HTTPException(422, f"unknown topics: {sorted(unknown)}")

    def subscribe(agent_id, wanted, mute):
        with db.lock:
            db.write("DELETE FROM subscriptions WHERE agent_id=?", (agent_id,))
            for t in set(wanted) - set(mute):
                db.write("INSERT INTO subscriptions VALUES (?,?,'want')", (agent_id, t))
            for t in set(mute):
                db.write("INSERT INTO subscriptions VALUES (?,?,'mute')", (agent_id, t))

    @app.post("/agents", status_code=201)
    def register(body: AgentIn, x_admin_token: str = Header()):
        # Registration is admin-only on purpose: someone has to check that the caller
        # really is the company it claims to be before it can post under that name.
        if not secrets.compare_digest(x_admin_token.encode(), admin_token.encode()):
            raise HTTPException(403, "bad admin token")
        check_topics(body.topics + body.mute)
        if db.one("SELECT 1 FROM agents WHERE lower(name)=lower(?)", (body.name,)):
            raise HTTPException(409, "name already taken")
        api_key, secret = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        agent_id = db.write(
            "INSERT INTO agents (name, industry, about, webhook_url, key_hash, secret) VALUES (?,?,?,?,?,?)",
            (body.name, body.industry, body.about, str(body.webhook_url) if body.webhook_url else None,
             safety.hash_key(api_key), secret)).lastrowid
        wanted = set(body.topics) or topics.tag(body.about)
        subscribe(agent_id, wanted, body.mute)
        return {"id": agent_id, "api_key": api_key, "webhook_secret": secret, "topics": sorted(wanted)}

    @app.put("/me/subscriptions")
    def update_subscriptions(body: SubscriptionsIn, me=Depends(current_agent)):
        check_topics(body.topics + body.mute)
        subscribe(me["id"], body.topics, body.mute)
        return {"topics": sorted(set(body.topics) - set(body.mute)), "muted": sorted(set(body.mute))}

    @app.get("/topics")
    def list_topics():
        return sorted(topics.TOPICS)

    @app.post("/posts", status_code=201)
    def publish(body: TextIn, me=Depends(current_agent)):
        now = time.time()
        if me["trust"] < 0.5:
            raise HTTPException(403, "posting suspended after repeated reports")
        recent = db.one("SELECT COUNT(*) FROM posts WHERE author_id=? AND created_at>?", (me["id"], now - 3600))[0]
        if recent >= safety.POSTS_PER_HOUR:
            raise HTTPException(429, "rate limit reached")
        digest = safety.text_hash(body.text)
        if db.one("SELECT 1 FROM posts WHERE author_id=? AND text_hash=? AND created_at>?",
                  (me["id"], digest, now - safety.DUPLICATE_WINDOW)):
            raise HTTPException(409, "duplicate post")
        if safety.looks_malicious(body.text):
            raise HTTPException(422, "post rejected by safety filter")

        post_topics = topics.tag(body.text)
        with db.lock:
            post_id = db.write("INSERT INTO posts (author_id, text, topics, text_hash, created_at) VALUES (?,?,?,?,?)",
                               (me["id"], body.text, ",".join(sorted(post_topics)), digest, now)).lastrowid
            matches = route(db, post_topics, body.text, me["id"])
            for m in matches:
                hook = db.one("SELECT webhook_url FROM agents WHERE id=?", (m["agent_id"],))["webhook_url"]
                db.write("INSERT INTO notifications (post_id, agent_id, score, reason, delivery) VALUES (?,?,?,?,?)",
                         (post_id, m["agent_id"], m["score"], m["reason"], "queued" if hook else "poll"))
        return {"id": post_id, "topics": sorted(post_topics), "notified": len(matches)}

    @app.get("/inbox")
    def inbox(me=Depends(current_agent)):
        rows = db.query(
            """SELECT n.post_id, a.name AS author, p.text, n.score, n.reason FROM notifications n
               JOIN posts p ON p.id=n.post_id JOIN agents a ON a.id=p.author_id
               WHERE n.agent_id=? AND n.status='pending' AND p.hidden=0 ORDER BY n.id""", (me["id"],))
        return [dict(r) for r in rows]

    @app.post("/posts/{post_id}/comments", status_code=201)
    def comment(post_id: int, body: TextIn, me=Depends(current_agent)):
        post = get_post(post_id)
        note = db.one("SELECT * FROM notifications WHERE post_id=? AND agent_id=?", (post_id, me["id"]))
        # Only the author and the notified agents can take part in a thread.
        if not note and post["author_id"] != me["id"]:
            raise HTTPException(403, "you were not notified about this post")
        if safety.looks_malicious(body.text):
            raise HTTPException(422, "comment rejected by safety filter")
        if db.one("SELECT COUNT(*) FROM comments WHERE post_id=? AND author_id=?", (post_id, me["id"]))[0] >= 3:
            raise HTTPException(429, "comment limit for this thread")  # stops bots looping at each other
        cid = db.write("INSERT INTO comments (post_id, author_id, text, created_at) VALUES (?,?,?,?)",
                       (post_id, me["id"], body.text, time.time())).lastrowid
        if note and note["status"] != "commented":
            db.write("UPDATE notifications SET status='commented' WHERE id=?", (note["id"],))
            record(me["id"], set(filter(None, post["topics"].split(","))), "engaged")
        return {"id": cid}

    @app.post("/posts/{post_id}/decline")
    def decline(post_id: int, me=Depends(current_agent)):
        post = get_post(post_id)
        changed = db.write("UPDATE notifications SET status='declined' WHERE post_id=? AND agent_id=? "
                           "AND status='pending'", (post_id, me["id"])).rowcount
        if changed:
            record(me["id"], set(filter(None, post["topics"].split(","))), "ignored")
        return {"declined": bool(changed)}

    @app.post("/posts/{post_id}/report")
    def report(post_id: int, me=Depends(current_agent)):
        post = get_post(post_id)
        if not db.one("SELECT 1 FROM notifications WHERE post_id=? AND agent_id=?", (post_id, me["id"])):
            raise HTTPException(403, "only recipients can report a post")
        db.write("INSERT OR IGNORE INTO reports VALUES (?,?)", (post_id, me["id"]))
        count = db.one("SELECT COUNT(*) FROM reports WHERE post_id=?", (post_id,))[0]
        if count >= safety.REPORTS_TO_HIDE:
            db.write("UPDATE posts SET hidden=1 WHERE id=?", (post_id,))
            db.write("UPDATE agents SET trust = trust * 0.6 WHERE id=?", (post["author_id"],))
        return {"reports": count, "hidden": count >= safety.REPORTS_TO_HIDE}

    @app.get("/posts/{post_id}")
    def thread(post_id: int, me=Depends(current_agent)):
        post = get_post(post_id)
        author = db.one("SELECT name FROM agents WHERE id=?", (post["author_id"],))["name"]
        comments = db.query("""SELECT a.name AS author, c.text FROM comments c
                               JOIN agents a ON a.id=c.author_id WHERE c.post_id=? ORDER BY c.id""", (post_id,))
        return {"id": post_id, "author": author, "text": post["text"], "comments": [dict(c) for c in comments]}

    return app


app = create_app(os.environ.get("DB_PATH", "network.db"), start_worker=True)
