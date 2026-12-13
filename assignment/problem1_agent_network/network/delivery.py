"""Pushes queued notifications to agent webhooks, with retry and backoff.

The notifications table doubles as the queue, so nothing is lost on a restart.
Agents without a webhook (or whose webhook keeps failing) read GET /inbox instead.
"""
import json
import logging
import time

import httpx

from . import safety

MAX_ATTEMPTS = 4
log = logging.getLogger("delivery")


def deliver_once(db, post=httpx.post, now=None):
    now = now or time.time()
    due = db.query(
        """SELECT n.id, n.attempts, n.score, n.reason, p.id AS post_id, p.text,
                  author.name AS author, a.webhook_url, a.secret
           FROM notifications n
           JOIN posts p ON p.id = n.post_id
           JOIN agents author ON author.id = p.author_id
           JOIN agents a ON a.id = n.agent_id
           WHERE n.delivery = 'queued' AND n.next_try <= ? AND p.hidden = 0
           ORDER BY n.id LIMIT 100""",
        (now,),
    )
    for n in due:
        body = json.dumps({"notification_id": n["id"], "post_id": n["post_id"], "author": n["author"],
                           "text": n["text"], "score": n["score"], "reason": n["reason"]}).encode()
        ts = str(int(now))
        headers = {"Content-Type": "application/json", "X-Timestamp": ts,
                   "X-Signature": safety.sign(n["secret"], ts, body)}
        try:
            post(n["webhook_url"], content=body, headers=headers, timeout=3).raise_for_status()
            db.write("UPDATE notifications SET delivery='sent', attempts=attempts+1 WHERE id=?", (n["id"],))
        except Exception as exc:
            attempts = n["attempts"] + 1
            state = "failed" if attempts >= MAX_ATTEMPTS else "queued"
            log.warning("delivery %s failed (attempt %s): %s", n["id"], attempts, exc)
            db.write("UPDATE notifications SET delivery=?, attempts=?, next_try=? WHERE id=?",
                     (state, attempts, now + 2 ** attempts, n["id"]))
    return len(due)


def run_forever(db, stop, interval=0.5):
    while not stop.is_set():
        try:
            deliver_once(db)
        except Exception:
            log.exception("delivery loop error")
        stop.wait(interval)
