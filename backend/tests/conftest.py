import os
import tempfile
from pathlib import Path

# Must be set before the app is imported.
_tmp = Path(tempfile.mkdtemp(prefix="proofline-test-"))
os.environ["LLM_MODE"] = "fake"
os.environ["DB_PATH"] = str(_tmp / "test.db")
os.environ["FRONTEND_DIST"] = str(_tmp / "no-dist")
