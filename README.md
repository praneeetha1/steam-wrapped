# Steam Wrapped

A fan-made year in review for your Steam library. Not affiliated with Valve.

Run locally: `.venv/bin/python server.py`, then open http://localhost:8765. Needs `STEAM_API_KEY` in `.env` or the environment.

Hosted: build the `Dockerfile` and set `STEAM_API_KEY` as a secret. The server reads `PORT`.

After rebuilding the catalog, refresh the packed copy: `.venv/bin/python -c "import recommend; recommend.pack()"`.
