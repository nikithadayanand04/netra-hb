"""Start the optional read API on localhost using the existing workspace database."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from netra.anaemia.api import make_server
from netra.investigation.db import Database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8670)
    options = parser.parse_args()
    db = Database()
    with make_server(db, options.port) as server:
        print(f"NETRA API at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
