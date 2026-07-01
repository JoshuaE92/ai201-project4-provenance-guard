"""Provenance Guard — Flask API.

Endpoints:
  POST /submit   classify a piece of text, return attribution + confidence + label
  POST /appeal   contest a classification; sets status "under_review" and logs it
  GET  /log      recent structured audit-log entries (docs / grading visibility)
  GET  /content/<id>   inspect a single stored submission
  GET  /health   liveness check
"""

import uuid

from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import db
from signals import cliche_signal, llm_signal, stylometric_signal
from scoring import score_text

app = Flask(__name__)

# In-memory storage is fine for local dev / grading. Rationale for limits below.
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

db.init_db()


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    creator_id = (data.get("creator_id") or "").strip()

    if not text:
        return jsonify({"error": "field 'text' is required"}), 400
    if not creator_id:
        return jsonify({"error": "field 'creator_id' is required"}), 400

    # --- run the detection pipeline ---
    llm = llm_signal(text)
    stylo = stylometric_signal(text)
    cliche = cliche_signal(text)
    result = score_text(llm, stylo, cliche)

    content_id = str(uuid.uuid4())
    created_at = db.now_iso()

    llm_score = llm["score"] if llm.get("available") else None

    record = {
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "ai_likelihood": result["ai_likelihood"],
        "llm_score": llm_score,
        "stylo_score": stylo["score"],
        "cliche_score": cliche["score"],
        "label": result["label"],
        "status": "classified",
        "created_at": created_at,
    }
    db.save_content(record)

    db.add_audit_entry({
        "event_type": "classification",
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "ai_likelihood": result["ai_likelihood"],
        "llm_score": llm_score,
        "stylo_score": stylo["score"],
        "cliche_score": cliche["score"],
        "status": "classified",
        "details": {
            "signals_used": result["breakdown"]["used"],
            "weights_effective": result["breakdown"]["weights_effective"],
            "llm_available": result["breakdown"]["llm_available"],
            "llm_reasoning": llm.get("reasoning") if llm.get("available") else None,
            "llm_error": None if llm.get("available") else llm.get("error"),
            "stylo_components": stylo.get("components"),
            "cliche_matches": cliche.get("matches"),
        },
    })

    return jsonify({
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "ai_likelihood": result["ai_likelihood"],
        "label": result["label"],
        "signals": {
            "llm_score": llm_score,
            "stylometric_score": stylo["score"],
            "cliche_score": cliche["score"],
            "llm_available": llm.get("available", False),
        },
        "status": "classified",
    })


@app.route("/appeal", methods=["POST"])
@limiter.limit("20 per hour")
def appeal():
    data = request.get_json(silent=True) or {}
    content_id = (data.get("content_id") or "").strip()
    reasoning = (data.get("creator_reasoning") or "").strip()

    if not content_id:
        return jsonify({"error": "field 'content_id' is required"}), 400
    if not reasoning:
        return jsonify({"error": "field 'creator_reasoning' is required"}), 400

    original = db.get_content(content_id)
    if not original:
        return jsonify({"error": f"no content found with id {content_id}"}), 404

    db.update_status(content_id, "under_review")

    db.add_audit_entry({
        "event_type": "appeal",
        "content_id": content_id,
        "creator_id": original["creator_id"],
        "attribution": original["attribution"],
        "confidence": original["confidence"],
        "ai_likelihood": original["ai_likelihood"],
        "llm_score": original["llm_score"],
        "stylo_score": original["stylo_score"],
        "cliche_score": original["cliche_score"],
        "status": "under_review",
        "details": {
            "appeal_reasoning": reasoning,
            "original_attribution": original["attribution"],
            "original_confidence": original["confidence"],
            "original_label": original["label"],
        },
    })

    return jsonify({
        "message": "Appeal received. Your submission is now under review by a human moderator.",
        "content_id": content_id,
        "status": "under_review",
        "original_attribution": original["attribution"],
        "original_confidence": original["confidence"],
        "appeal_reasoning": reasoning,
    })


@app.route("/content/<content_id>", methods=["GET"])
def content(content_id):
    record = db.get_content(content_id)
    if not record:
        return jsonify({"error": "not found"}), 404
    record.pop("text", None)  # don't echo the full text back
    return jsonify(record)


@app.route("/log", methods=["GET"])
def log():
    limit = request.args.get("limit", default=50, type=int)
    return jsonify({"entries": db.get_log(limit=limit)})


@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({
        "error": "rate limit exceeded",
        "detail": str(e.description),
    }), 429


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
