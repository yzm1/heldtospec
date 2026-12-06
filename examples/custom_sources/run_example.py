"""Run ex_custom_source.yaml through the RestApiPlugin, with no network.

The plugin handles paths ending in `.json-api` (see api_source.py). This script
serves the users from examples/data/users.json on a local HTTP server, points
the config's `users` file at `http://127.0.0.1:<port>/users.json-api` through
the `USERS_API_URL` variable the config reads, and checks that the plugin, not
the built-in JSON loader, produced the rows.

Run from anywhere:

    python examples/custom_sources/run_example.py

It exits 0 when the plugin loaded one row per user and the checks passed,
and nonzero otherwise.
"""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1]
# Import api_source from this directory; importing it registers the plugin.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import api_source as _api_source  # noqa: E402,F401 - registers the source plugin

from heldtospec.api import validate  # noqa: E402

USERS = json.loads((EXAMPLES / "data" / "users.json").read_text())["users"]


class UsersHandler(BaseHTTPRequestHandler):
    """Serves the user list as a JSON array at /users, like a REST endpoint."""

    def do_GET(self) -> None:
        if self.path != "/users":
            self.send_error(404)
            return
        body = json.dumps(USERS).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), UsersHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        # The plugin strips `.json-api` and fetches http://127.0.0.1:<port>/users.
        os.environ["USERS_API_URL"] = (
            f"http://127.0.0.1:{server.server_address[1]}/users.json-api"
        )
        config_path = EXAMPLES / "ex_custom_source.yaml"
        print(f"Running {config_path} against {os.environ['USERS_API_URL']}")
        result = validate(config_path)
    finally:
        server.shutdown()
        server.server_close()

    print(result.results)
    row_count = result.results.filter(result.results["metric"] == "row_count")
    loaded = row_count["value"][0] if row_count.height else None
    if loaded != len(USERS):
        print(
            f"Expected {len(USERS)} rows from the plugin, got {loaded}: "
            "the plugin did not load this source."
        )
        return 1
    print(f"RestApiPlugin loaded {loaded} users; exit code {result.exit_code}")
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
