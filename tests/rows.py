"""Fifty rows for /json/{count}."""
import json, random

r = random.Random(1); words = ["Alpha", "Rapid", "Core", "Widget", "Valve", "Sensor", "Relay", "Pro"]
print(json.dumps([{"id": i + 1, "name": r.choice(words) + " " + r.choice(words), "category": r.choice(["tools", "electronics", "home"]),
    "price": r.randrange(1, 500), "quantity": r.randrange(1, 100), "active": r.random() < 0.7, "tags": r.sample(["sale", "heavy-duty", "popular", "fast", "new", "wireless"], r.randrange(1, 5)),
    "rating": {"score": r.randrange(50), "count": r.randrange(500)}} for i in range(50)], indent=2))
