# Validation of the replacement model

Run `python validate.py` with Python 3.11+. See results.json for every parameter.
All runs use 288 ports and seed 42. Injection lasts 1,280 ns. Rates cover
the last 1,024 ns. Drain adds up to 1,600 ns for outstanding work only.
Demand and output use full external cell slots as a percentage of 115.2 Tb/s.
Peak port is the busiest port averaged over the rate window.
Queue counts are source cells at injection stop. Tail times include source waiting
and cover transactions generated after warmup. A dash suppresses censored tails.
A completed drain also requires all credits back.

|Traffic|Load|Override|Demand %|Output %|Peak port Gb/s|Queued|P99 ns|Drained|
|---|---:|---|---:|---:|---:|---:|---:|---|
|uniform|50%|default|50.111|50.209|255.0|37|94|True|
|uniform|80%|credits=64|80.21|80.326|372.0|268|118|True|
|uniform|80%|default|80.21|80.326|372.0|268|118|True|
|incast|50%|port_credits=0|12.602|0.347|400.0|17482|—|False|
|incast|50%|default|12.602|0.347|400.0|17690|—|False|
|agentic|50%|default|49.957|49.642|319.0|1580|290|True|
|agentic|80%|default|79.935|63.788|400.0|24718|1078|True|
|agentic|80%|port_credits=0|79.935|76.582|400.0|4777|476|True|
|parity|100%|route=parity|24.947|14.22|237.0|12859|1143|True|
|parity|100%|default|24.947|24.436|400.0|971|174|True|
|remote|90%|default|89.996|87.453|398.0|3487|380|True|
|permutation|100%|default|100.303|98.055|400.0|4005|186|True|
|local|100%|default|100.303|98.055|400.0|4005|184|True|
|memory|80%|default|79.49|67.333|387.0|18309|879|True|
|memory|80%|scheduler=banked|79.49|66.528|384.0|19397|933|True|
|memory|80%|scheduler=ideal|79.49|67.324|381.0|18429|946|True|
|hotspot|70%|default|70.186|1.684|400.0|97552|—|False|
|ring|90%|default|90.274|90.135|400.0|748|123|True|
|moe|80%|default|78.5|51.644|400.0|38649|—|False|
|kv|80%|default|80.861|56.664|400.0|37314|—|False|
|gather|80%|cell=64|80.172|25.539|123.0|145668|—|False|

Incast overloads one output by design. Parity drives only IO 0, so its
aggregate ceiling is 25%. Compare its two routes on the same random trace.
An undrained row means outstanding work remains. It cannot establish eventual
delivery. A drained finite trace cannot establish stability under sustained load.
These are regression experiments, not confidence intervals or silicon estimates.
The previous T1–T11 results used different service and rejection rules and are retired.

