need(){ for s in "$@"; do cat queue*.log | grep -q "SHOT $s " || return 1; done; }
b(){ g=$1; shift; while ! need "$@"; do sleep 5; done; python3 build.py $g 2>&1 | grep -E "final/|Error|line" ; }
b tyre tyre_b tyre_b_slick
b super super_a super_b super_c
b turbo turbo_a turbo_b turbo_c
b boxer boxer_a boxer_b
b v12 v12_a v12_b
b planet planet_hold_b planet_lock_a
b clutch clutch_open_b clutch_closed_b clutch_burn_b
b damper damper_a damper_b
b spark spark_a spark_b
b emotor emotor_a emotor_b
b abs abs_a abs_b abs_c
b pump pump_a pump_b
echo ALLDONE
