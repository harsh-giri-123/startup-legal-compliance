# Sourced by run_*_test.sh: the development identity provider and the server on a temporary database, behind one
# local reverse proxy on $PORT (the identity provider under /realms/, like Keycloak behind Caddy in production).
# Needs PORT and TMP. Sets SRV (all three process ids).
APP_PORT=$((PORT + 1000)); IDP_PORT=$((PORT + 2000))
python3 -m tests.support.fake_idp --port "$IDP_PORT" --public-base "http://127.0.0.1:$PORT" >"$TMP/idp.log" 2>&1 & P1=$!
python3 -m tests.support.dev_proxy --port "$PORT" --app-port "$APP_PORT" --idp-port "$IDP_PORT" >"$TMP/proxy.log" 2>&1 & P2=$!
for i in $(seq 1 100); do curl -sf "http://127.0.0.1:$IDP_PORT/realms/test/.well-known/openid-configuration" >/dev/null && break; sleep 0.2; done
LOT_OIDC_ISSUER="http://127.0.0.1:$PORT/realms/test" LOT_OIDC_INTERNAL_URL="http://127.0.0.1:$IDP_PORT" LOT_OIDC_CLIENT_SECRET=test-client-secret-0123456789 \
LOT_OIDC_ALLOW_HTTP=1 LOT_APP_URL="http://127.0.0.1:$PORT" python3 -m server --db "$TMP/e2e.db" --port "$APP_PORT" >"$TMP/server.log" 2>&1 & P3=$!
SRV="$P1 $P2 $P3"
for i in $(seq 1 50); do curl -sf "http://127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 0.2; done
