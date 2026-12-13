"""Runs the Swiggy example end to end, in process. No server needed: python demo.py"""
from fastapi.testclient import TestClient

from agent import process_inbox
from network.app import create_app

PROFILES = [
    {"name": "Swiggy", "industry": "Food delivery", "about": "Food delivery from restaurants.",
     "topics": ["food-delivery", "payments"], "replies": {}},
    {"name": "PhonePe", "industry": "Payments", "about": "UPI payments and cashback offers with merchants.",
     "topics": ["payments", "offers"],
     "replies": {"diwali": "Extra Rs 50 cashback when you pay for Swiggy orders with PhonePe UPI on Diwali."}},
    {"name": "HDFC Bank", "industry": "Banking", "about": "Credit and debit card offers and EMI.",
     "topics": ["cards-banking", "offers"],
     "replies": {"diwali": "We can look at an added HDFC card discount on the same orders."}},
    {"name": "Flipkart", "industry": "E-commerce", "about": "Online shopping marketplace and festive sales.",
     "topics": ["ecommerce", "logistics"], "replies": {}},
    {"name": "Bajaj Auto", "industry": "Automobiles", "about": "Motorcycles, scooters and EVs.",
     "topics": ["vehicles", "lending"],
     "replies": {"scooter": "Happy to talk about two-wheelers for delivery fleets."}},
]


def main():
    client = TestClient(create_app(admin_token="demo"))
    keys = {}
    for p in PROFILES:
        body = {k: p[k] for k in ("name", "industry", "about", "topics")}
        keys[p["name"]] = client.post("/agents", json=body, headers={"X-Admin-Token": "demo"}).json()["api_key"]

    swiggy = {"X-API-Key": keys["Swiggy"]}
    for text in ["5% off all deliveries on Diwali.", "New electric scooter fleet for our delivery partners."]:
        post = client.post("/posts", json={"text": text}, headers=swiggy).json()
        print(f"\nSwiggy: {text}\n  topics={post['topics']}")
        for p in PROFILES[1:]:
            for item in client.get("/inbox", headers={"X-API-Key": keys[p["name"]]}).json():
                print(f"  notified {p['name']} (score {item['score']}, {item['reason']})")
            process_inbox(client, p, keys[p["name"]])
        for c in client.get(f"/posts/{post['id']}", headers=swiggy).json()["comments"]:
            print(f"  > {c['author']}: {c['text']}")


if __name__ == "__main__":
    main()
