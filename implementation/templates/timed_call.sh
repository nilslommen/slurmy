#!/usr/bin/env bash
# Bash's built-in timer needs no GNU time package on the compute node.
# Keep solver/limiter diagnostics separate from the timing record.
TIMEFORMAT='%R %U %S'
# Arguments: the limiter script (the solver's by default) and where to write its timing.
{ time bash "$CALL_DIR/${1:-limiter.sh}" 2>> "$CONTROLLER_LOG"; } 2> "${2:-$TIMING_LOG}"
