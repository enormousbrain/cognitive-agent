"""Run from the cognitive-agent repository with the SDK on sys.path."""
import os
import re

from cognitive_agent.sdk import HOSTED, LOCAL, TOKEN, EntityClient

base = os.getenv("EB_BASE_URL", LOCAL)
if base != HOSTED and not re.fullmatch(r"http://127\.0\.0\.1(?::[0-9]{1,5})?", base):
    raise ValueError("Expected the hosted API or a local lab")
client = EntityClient(base, os.getenv("EB_ENTITY_ID"), os.getenv("EB_API_KEY"))
entity = client.describe()
if entity["id"] != client.entity_id or not isinstance(entity["name"], str) or TOKEN.search(entity["name"]):
    raise ValueError("Unexpected entity")
print(entity["name"])
