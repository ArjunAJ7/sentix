#!/usr/bin/env bash
# Runs the naive agent, then the fixed one, on the same task, and keeps both outputs.
set -u
cd "$(dirname "$0")"
Q="${1:-checkout totals rounding wrong for multi-currency carts}"
echo "=== v1 (naive) ==="; python3 agent.py "$Q" 2>&1 | tee -a runs.log
echo; echo "=== v2 (instrumented + fixed) ==="; python3 agent_v2.py "$Q" 2>&1 | tee -a runs.log
