while pgrep -f "s_engine.py a b" >/dev/null; do sleep 3; done
P=v/bin/python
$P s_brakes.py; $P s_rotary.py; $P s_dct.py n r b cr cb; K=cross $P s_v8.py; K=flat $P s_v8.py
K=down $P s_wing.py; K=drs $P s_wing.py; K=ok $P s_valves.py; K=float $P s_valves.py
K=turn $P s_diff.py; K=straight $P s_diff.py a; K=slip $P s_diff.py a
$P s_tyre.py; K=slick $P s_tyre.py; $P s_super.py
