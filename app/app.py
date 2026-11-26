import os
from flask import Flask, jsonify

app = Flask(__name__)
VERSION = os.getenv("APP_VERSION", "v1.0.0")
IS_HEALTHY = os.getenv("SIMULATE_HEALTHY", "true").lower() == "true"

@app.route("/")
def index():
    return jsonify({"service": "ecs-demo", "version": VERSION, "status": "running"})

@app.route("/health")
def health():
    if not IS_HEALTHY:
        return jsonify({"status": "unhealthy"}), 500
    return jsonify({"status": "healthy"}), 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)