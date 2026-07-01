#!/usr/bin/env bash
# Provenance Guard — short end-to-end demo.
# Run the server first (Terminal 1):  ../.venv/bin/python app.py
# Then run this (Terminal 2):         bash demo.sh

set -e
BASE="http://127.0.0.1:5000"
PY="../.venv/bin/python"
pp() { $PY -m json.tool; }
pause() { echo; read -rp "  ↵ press enter…" _; echo; }

echo "════════════════════════════════════════════════════"
echo "  PROVENANCE GUARD — DEMO"
echo "════════════════════════════════════════════════════"

echo; echo "1) Clearly AI-generated text → should be 'likely_ai'"
curl -s -X POST $BASE/submit -H "Content-Type: application/json" \
 -d '{"text":"Furthermore, it is important to note that artificial intelligence represents a paradigm shift. Moreover, stakeholders must delve into the multifaceted tapestry of ethical considerations.","creator_id":"demo-ai"}' | pp
pause

echo "2) Clearly human text → should be 'likely_human' (and we save its ID)"
RESP=$(curl -s -X POST $BASE/submit -H "Content-Type: application/json" \
 -d '{"text":"ok so i finally tried that new ramen place downtown and honestly? underwhelming. broth was fine but WAY too salty and i was thirsty for hours. probably wont go back.","creator_id":"demo-human"}')
echo "$RESP" | pp
CID=$(echo "$RESP" | $PY -c "import sys,json;print(json.load(sys.stdin)['content_id'])")
pause

echo "3) Borderline formal text → should be 'uncertain'"
curl -s -X POST $BASE/submit -H "Content-Type: application/json" \
 -d '{"text":"The relationship between monetary policy and asset price inflation has been extensively studied. Central banks face a tension between price stability and the consequences of prolonged low interest rates.","creator_id":"demo-formal"}' | pp
pause

echo "4) Appeal the human submission → status flips to 'under_review'"
curl -s -X POST $BASE/appeal -H "Content-Type: application/json" \
 -d "{\"content_id\":\"$CID\",\"creator_reasoning\":\"I wrote this myself from personal experience.\"}" | pp
pause

echo "5) Audit log → every decision + the appeal, structured"
curl -s "$BASE/log?limit=4" | pp
pause

echo "6) Rate limiting → 10 submits/min per IP (cumulative for this demo),"
echo "   so once the budget is spent the rest return 429"
for i in $(seq 1 12); do
  code=$(curl -s -o /dev/null -w "%{http_code}" -X POST $BASE/submit \
    -H "Content-Type: application/json" \
    -d '{"text":"short rate limit test submission here.","creator_id":"rl"}')
  echo "  request $i -> HTTP $code"
done

echo; echo "✓ demo complete"
