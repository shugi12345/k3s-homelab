"""Demo Flask service — the app the CI/CD pipeline ships end to end."""
import os

from flask import Flask, jsonify

app = Flask(__name__)

VERSION = os.environ.get("VERSION", "dev")


@app.get("/")
def index():
    return jsonify(status="ok", version=VERSION)


@app.get("/healthz")
def healthz():
    return jsonify(status="healthy")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
