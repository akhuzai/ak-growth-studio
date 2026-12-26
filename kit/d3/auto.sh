need(){ for s in "$@"; do grep -qh "SHOT $s " queue.log engine.log || return 1; done; }
b(){ g=$1; shift; while ! need "$@"; do sleep 5; done; python3 build.py $g 2>&1 | grep -E "final/|Error|line" ; }
b engine engine_a engine_b
b brakes brakes_hot brakes_close brakes_edge
b rotary rotary_a rotary_b
b dct dct_cr dct_cb dct_b
b v8 v8_cross_b v8_flat_b
b wing wing_down_b wing_drs_b
b valves valves_ok_b valves_float_b
b diff diff_turn_b diff_straight_a diff_slip_a
b tyre tyre_b tyre_slick_b
b super super_a super_b super_c
echo ALLDONE
