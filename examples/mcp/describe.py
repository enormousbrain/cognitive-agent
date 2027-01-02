"""Run from the cognitive-agent repository with the SDK on sys.path."""
from cognitive_agent.sdk import EntityClient

client = EntityClient.from_env()
print(client.describe()["name"])

# After the user approves a conversation, with a talk grant:
# print(client.turn("Hello!", request_id="first-hello")["reply"])
# Use a new request ID for the next distinct turn.
