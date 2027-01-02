"""Launch from a trusted checkout even when the client's project is elsewhere."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from cognitive_agent.entity_mcp import main
    main()
