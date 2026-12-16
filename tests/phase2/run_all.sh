#!/usr/bin/env bash
# Phase 1-4 test suites, the corporate events engine, plus multi-tenancy/Keycloak (fake OIDC provider; tests/keycloak/run_e2e.py needs a real Keycloak). Usage: tests/phase2/run_all.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
echo "== Phase 1 engine tests"; python3 -m unittest tests.test_engine 2>&1 | tail -3
echo "== Phase 1 build + QA";   python3 src/build.py >/dev/null && echo "build QA OK"
git checkout -- data/legal_obligation_master.xlsx docs/07_validation_report.md 2>/dev/null || true   # timestamp-only noise
echo "== Phase 2 tests";        (cd tests/phase2 && python3 -W ignore -m unittest test_rules test_scenarios test_coverage test_api -v 2>&1 | tail -n 4)
echo "== Phase 3 tests";        (cd tests/phase3 && python3 -W ignore -m unittest test_tasks test_notifications test_api3 -v 2>&1 | tail -n 4)
echo "== Phase 4 tests";        (cd tests/phase4 && python3 -W ignore -m unittest test_governance test_documents_api test_integration test_cap_table test_doc_engine test_founders -v 2>&1 | tail -n 4)
echo "== Corporate events tests"; (cd tests/events && python3 -W ignore -m unittest test_events test_migration test_events_api -v 2>&1 | tail -n 4)
echo "== Tenancy + Keycloak tests"; (cd tests/tenancy && python3 -W ignore -m unittest test_oidc test_auth_api test_isolation test_platform_view test_migration test_backup test_http_framing -v 2>&1 | tail -n 4)
echo "== Release management tests"; (cd tests/releases && python3 -W ignore -m unittest test_releases -v 2>&1 | tail -n 4)
