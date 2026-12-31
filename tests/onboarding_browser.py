"""Optional real browser check. Run with Playwright for Node installed and BROWSER_PATH set."""
import json
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time
from unittest.mock import patch

import uvicorn

from backend.config import Settings
from backend.main import create_app
from test_recommendations import response
from test_recovery import FakeVault
from test_career_profile import document


def run(offline=False, agent=False, combined=False):
    job = dict(company="Example", title="Engineer", req="123", id="123", board="lever:example",
               location="US", pay="$200,000 to $220,000", url="https://jobs.lever.co/example/123",
               description="Required Python tools. Build Python services for teams.")
    answer = dict(gaps=[], criteria=[
        dict(quote="Required Python tools", priority="required", match="DIRECT", sources=["b3"]),
        dict(quote="Python services for teams", priority="responsibility", match="TRANSFERABLE", sources=["b5"])],
        edits=[dict(id="b3", text="Built reliable Python tools.", sources=["b3"], criterion=0),
               dict(id="b5", text="Built Python services for 12 teams.", sources=["b5"], criterion=1)])

    with (TemporaryDirectory() as root, socket.socket() as sock,
          patch("backend.apply.sources.listings", return_value=([job], 0)),
          patch("backend.apply.sources.verify", return_value=True),
          patch("backend.resume_pipeline.openai_responder") as writer,
          patch("backend.model_setup.MacKeychain", return_value=FakeVault()),
          patch("backend.model_setup.catalog", return_value={"demo": "Demo"}),
          patch("backend.recommendations.generate", return_value=json.dumps(response())) as generate):
        path = Path(root) / "example.pdf"
        path.write_bytes(document("Example Tester", "tester@example.invalid", "Professional Experience",
                                  "Example Labs 2021 to Present", "Software Engineer",
                                  "Built an automated testing platform for retail teams.",
                                  "Led a software quality initiative.", "Skills", "Python, SQL"))
        if agent:
            first, second = answer["edits"]
            rejected = dict(answer, edits=[dict(first, text="Built reliable Python tools for engineering teams."), second])
            writer.return_value.side_effect = [json.dumps(rejected), json.dumps(dict(edits=[first]))]
            path.write_bytes(document("Example Candidate", "test@example.invalid", "Professional Summary",
                                      "Built reliable Python tools for engineering teams.", "Experience",
                                      "- Developed Python services for 12 teams."))
        sock.bind(("127.0.0.1", 0))
        app = create_app(Settings(Path(root)))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            subprocess.run(["node", str(Path(__file__).with_suffix(".cjs")),
                            f"http://127.0.0.1:{sock.getsockname()[1]}", str(path),
                            "combined" if combined else "agent" if agent else "offline" if offline else "connected"], check=True, timeout=60)
            assert generate.call_count == (0 if offline else 1)
            facts = app.state.career.records("fact")
            if agent:
                assert writer.return_value.call_count == 2
                if not combined:
                    assert app.state.career.get_profile().compensation == "$210,000 to $230,000"
            elif offline:
                assert not facts
            else:
                assert len(facts) == 1 and facts[0]["status"] == "approved"
            assert not app.state.career.history()
        finally:
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    run(agent=True, combined=True)
    run(agent=True)
    run()
    run(offline=True)
