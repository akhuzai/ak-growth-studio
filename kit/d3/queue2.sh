while pgrep -f "bash queue.sh" >/dev/null; do sleep 3; done
P=v/bin/python
$P s_turbo.py; K=boxer $P s_multi.py; K=v12 $P s_multi.py; K=hold $P s_planet.py; K=lock $P s_planet.py a
for k in open closed burn; do K=$k $P s_clutch.py; done
$P s_damper.py; $P s_spark.py; $P s_emotor.py; $P s_abs.py; $P s_pump.py
