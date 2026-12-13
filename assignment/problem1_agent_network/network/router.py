"""Decides who gets notified about a post.

1. Candidates: only agents subscribed to one of the post's (expanded) topics. This is
   an index lookup, so agents with no connection to the post are never even scored.
2. Score: topic match, text overlap, and this agent's past reaction to the topic.
3. Cut: drop anything under the threshold and keep the best N.
"""
import math
import re
from collections import Counter

from . import topics as T

THRESHOLD = 0.45
MAX_RECIPIENTS = 20
# Generic topics say little on their own: a shared "festive" is not a reason to notify.
BROAD = {"offers", "festive"}
STOPWORDS = set("a an and are as at be by for from in is it of on or our the to we with all you your".split())


def _words(text):
    return Counter(w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOPWORDS)


def text_similarity(a, b):
    va, vb = _words(a), _words(b)
    dot = sum(va[w] * vb[w] for w in va)
    norm = math.sqrt(sum(v * v for v in va.values())) * math.sqrt(sum(v * v for v in vb.values()))
    return dot / norm if norm else 0.0


def engagement_factor(engaged, ignored):
    """0.7 to 1.3. The +2/+2 prior stops one or two events from swinging the result."""
    rate = (engaged + 2) / (engaged + ignored + 4)
    return 0.7 + 0.6 * rate


def route(db, post_topics, text, author_id):
    weights = T.expand(post_topics)
    if not weights:
        return []
    marks = ",".join("?" * len(weights))
    rows = db.query(
        f"""SELECT a.id, a.about, s.topic FROM agents a
            JOIN subscriptions s ON s.agent_id = a.id AND s.kind = 'want'
            WHERE a.active = 1 AND a.id != ? AND s.topic IN ({marks})
              AND a.id NOT IN (SELECT agent_id FROM subscriptions
                               WHERE kind = 'mute' AND topic IN ({",".join("?" * len(post_topics))}))""",
        (author_id, *weights, *post_topics),
    )
    candidates = {}
    for r in rows:
        candidates.setdefault(r["id"], {"about": r["about"], "topics": []})["topics"].append(r["topic"])

    results = []
    for agent_id, c in candidates.items():
        specific = [t for t in c["topics"] if t not in BROAD]
        if not specific:
            continue
        best = max(specific, key=lambda t: weights[t])
        extra = 0.05 * (len(c["topics"]) - 1)
        score = 0.75 * weights[best] + extra + 0.25 * text_similarity(text, c["about"])

        seen = db.one("SELECT engaged, ignored FROM feedback WHERE agent_id=? AND topic=?", (agent_id, best))
        score *= engagement_factor(*(seen or (0, 0)))

        if score >= THRESHOLD:
            results.append({"agent_id": agent_id, "score": round(min(score, 1.0), 3),
                            "reason": "matched " + ", ".join(sorted(c["topics"])), "topic": best})
    results.sort(key=lambda r: (-r["score"], r["agent_id"]))
    return results[:MAX_RECIPIENTS]
