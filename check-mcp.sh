#!/usr/bin/env bash
# Smoke test a running custom MCP server over plain curl.
#
#   ./check-mcp.sh https://host/prefix                    # streamable HTTP at <base>/mcp
#   MCP_BEARER=<token> ./check-mcp.sh https://host/prefix  # through an OAuth-protected gateway
#   MCP_KEY=<key> ./check-mcp.sh https://host/prefix       # server-side MCP_SERVER_API_KEY
#   MCP_KEY_HEADER=<name>                                  # its header, when MCP_AUTH_HEADER is not the default
#   MCP_INSECURE=1                                         # accept a certificate curl does not trust (testing only)
#   ./check-mcp.sh --sse http://host:8080                                 # legacy SSE transport
#
# Pass the base URL WITHOUT the trailing /mcp or /sse.

MODE=http
if [ "${1:-}" = "--sse" ]; then MODE=sse; shift; fi

BASE="${1:?usage: $0 [--sse] <base-url>   e.g. https://host/prefix}"
BASE="${BASE%/}"; BASE="${BASE%/sse}"; BASE="${BASE%/mcp}"

AUTH=()
[ -n "${MCP_INSECURE:-}" ] && AUTH+=(-k)
[ -n "${MCP_KEY:-}" ] && AUTH+=(-H "${MCP_KEY_HEADER:-X-MCP-API-Key}: $MCP_KEY")
[ -n "${MCP_BEARER:-}" ] && AUTH+=(-H "Authorization: Bearer $MCP_BEARER")

INIT='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
INITIALIZED='{"jsonrpc":"2.0","method":"notifications/initialized"}'
LIST='{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}'

print_tools() {
  python3 -c '
import sys, json
try:
    tools = json.load(sys.stdin)["result"]["tools"]
    print("\n".join("        - " + t["name"] for t in tools))
except Exception:
    print("        (could not parse tool names)")
' 2>/dev/null || echo "        (python3 unavailable - raw response above)"
}

echo "Testing: $BASE ($MODE)"
echo

echo "[1/3] health"
CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${AUTH[@]}" "$BASE/health")
echo "      HTTP $CODE"
if [ "$CODE" != "200" ]; then
  echo "      FAIL - server not reachable at this path."
  echo "      401 => the route requires a token; set MCP_BEARER (gateway OAuth) or MCP_KEY."
  echo "      404 => wrong prefix (MCP_BASE_PATH must match what the gateway passes on)."
  echo "      503/000 => the gateway or a firewall does not reach the server, or the certificate is not trusted."
  exit 1
fi

if [ "$MODE" = "http" ]; then
  post() {
    curl -s --max-time 30 "${AUTH[@]}" -X POST "$BASE/mcp" \
      -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
      -w '\n%{http_code}' -d "$1"
  }

  echo "[2/3] initialize"
  OUT=$(post "$INIT"); CODE=$(echo "$OUT" | tail -1); BODY=$(echo "$OUT" | sed '$d')
  echo "      HTTP $CODE"
  if [ "$CODE" != "200" ]; then
    echo "      FAIL - $BODY"
    echo "      401/403 => token not accepted on this route.  404 => /mcp is not published on the gateway."
    exit 1
  fi
  post "$INITIALIZED" > /dev/null

  echo "[3/3] tools/list"
  OUT=$(post "$LIST"); CODE=$(echo "$OUT" | tail -1); BODY=$(echo "$OUT" | sed '$d')
  echo "      HTTP $CODE"
  if [ "$CODE" = "200" ] && echo "$BODY" | grep -q '"tools"'; then
    echo "      OK - tools discovered:"
    echo "$BODY" | print_tools
    echo
    echo "RESULT: PASS - use this URL in Neural Factory (transport: Streamable HTTP):"
    echo "  $BASE/mcp"
  else
    echo "      FAIL - $BODY"
    exit 1
  fi
  exit 0
fi

# --- legacy SSE transport ---
STREAM=$(mktemp)
trap 'rm -f "$STREAM"' EXIT

echo "[2/3] SSE handshake"
curl -s -N "${AUTH[@]}" -H 'Accept: text/event-stream' --max-time 15 "$BASE/sse" > "$STREAM" &
SSE_PID=$!
sleep 3

EP=$(grep -m1 '^data: ' "$STREAM" | sed 's/^data: //' | tr -d '\r')
if [ -z "$EP" ]; then
  echo "      FAIL - no endpoint advertised."
  if grep -qi unauthorized "$STREAM"; then echo "      Server returned Unauthorized - set MCP_KEY or MCP_BEARER."; fi
  echo "      Empty response => a proxy in front buffers the stream; use the /mcp transport instead."
  kill $SSE_PID 2>/dev/null; exit 1
fi
echo "      endpoint: $EP"

ORIGIN=$(printf '%s' "$BASE" | sed -E 's#(https?://[^/]+).*#\1#')
case "$EP" in
  http*) POST="$EP" ;;
  *)     POST="$ORIGIN$EP" ;;
esac

echo "[3/3] initialize + tools/list"
for BODY in "$INIT" "$INITIALIZED" "$LIST"; do
  curl -s -o /dev/null "${AUTH[@]}" -X POST "$POST" -H 'Content-Type: application/json' -d "$BODY"
  sleep 1
done
sleep 2
kill $SSE_PID 2>/dev/null
wait $SSE_PID 2>/dev/null

if grep -q '"id":2' "$STREAM"; then
  echo "      OK - tools discovered:"
  grep '"id":2' "$STREAM" | head -1 | sed 's/^data: //' | print_tools
  echo
  echo "RESULT: PASS - use this URL in Neural Factory (transport: SSE):"
  echo "  $BASE/sse"
else
  echo "      FAIL - handshake opened but tools/list returned nothing."
  echo "      Typical cause: the messages/ path is not routed to the server."
  exit 1
fi
