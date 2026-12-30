#!/usr/bin/env bash
# Model-checks shop payments with TLA+. The current code must pass; the two older versions must fail, which
# proves that the model can still see the bugs it is here for. Needs Java 11+.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
jar="${TLA2TOOLS_JAR:-${XDG_CACHE_HOME:-$HOME/.cache}/narna/tla2tools-1.7.4.jar}"
sha=936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88
if [ ! -f "$jar" ]; then
  mkdir -p "$(dirname "$jar")"
  curl -fsSL -o "$jar" https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar
fi
echo "$sha  $jar" | sha256sum -c - >/dev/null
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp "$here"/*.tla "$here"/*.cfg "$work"
cd "$work"

run() { java -XX:+UseParallelGC -cp "$jar" tlc2.TLC -workers auto -config "$1.cfg" MC > "$1.log" 2>&1; }

if ! run current; then cat current.log; echo "FAIL: the payment rules break in the model of the current code"; exit 1; fi
echo "ok    current code: $(grep 'distinct states found' current.log | tail -1)"
for pair in "before-one-commit NoPaymentIsLost" "before-balance-lock BalanceIsRight"; do
  read -r name rule <<< "$pair"
  if run "$name" || ! grep -q "Invariant $rule is violated" "$name.log"; then
    cat "$name.log"; echo "FAIL: $name no longer breaks $rule, so the model has gone blind"; exit 1
  fi
  echo "ok    $name breaks $rule, as it should"
done
