# Switch v3 validation

Run `python validate.py` with Python 3.11+. See results.json for every parameter.
All runs use 288 ports and seed 42. Injection lasts 1,280 ns. Rates cover
the last 1,024 ns. Drain adds up to 1,600 ns for outstanding work only.
Demand and output use full external cell slots as a percentage of 115.2 Tb/s.
Peak port is the busiest port averaged over the rate window.
Queued counts source cells at injection stop. Remaining counts all undelivered cells after drain. Tail times include source waiting
and cover transactions generated after warmup. A dash suppresses censored tails.
A completed drain also requires all credits back.

|Traffic|Load|Override|Demand %|Output %|Payload %|Peak port Gb/s|Queued|Remaining|P99 ns|Drained|
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
|uniform|50%|default|50.111|50.209|50.209|255.0|37|0|94|True|
|uniform|80%|credits=64|80.21|80.326|80.326|372.0|268|0|118|True|
|uniform|80%|default|80.21|80.326|80.326|372.0|268|0|118|True|
|incast|50%|port_credits=0|12.602|0.347|0.347|400.0|17482|17113|—|False|
|incast|50%|default|12.602|0.347|0.347|400.0|17690|17113|—|False|
|agentic|50%|default|49.957|49.642|45.007|319.0|1580|0|290|True|
|agentic|80%|default|79.935|63.788|57.834|400.0|24718|0|1078|True|
|agentic|80%|port_credits=0|79.935|76.582|69.27|400.0|4777|0|476|True|
|parity|100%|route=parity|24.947|14.22|14.22|237.0|12859|0|1143|True|
|parity|100%|default|24.947|24.436|24.436|400.0|971|0|174|True|
|remote|90%|default|89.996|87.453|87.453|398.0|3487|0|380|True|
|permutation|100%|default|100.303|98.055|98.055|400.0|4005|0|186|True|
|local|100%|default|100.303|98.055|98.055|400.0|4005|0|184|True|
|memory|80%|default|79.49|67.333|63.545|387.0|18309|0|879|True|
|memory|80%|scheduler=banked|79.49|66.528|62.804|384.0|19397|0|933|True|
|memory|80%|scheduler=ideal|79.49|67.324|63.552|381.0|18429|0|946|True|
|hotspot|70%|default|70.186|1.684|1.684|400.0|97552|94756|—|False|
|ring|90%|default|90.274|90.135|90.135|400.0|748|0|123|True|
|moe|80%|default|78.5|51.644|51.644|400.0|38649|0|—|False|
|kv|80%|default|80.861|56.664|56.664|400.0|37314|224|—|False|
|gather|80%|cell=64|80.172|25.539|25.539|123.0|145668|58955|—|False|
|remote_incast|50%|default|12.602|0.347|0.347|400.0|17690|17113|—|False|
|gather|80%|cell=64, port_credits=128|80.172|38.192|38.192|189.5|107721|13628|—|False|
|gather|80%|cell=64, credits=512|80.172|56.25|56.25|254.0|66426|0|1101|True|
|gather|80%|cell=64, credits=512, port_credits=128|80.172|80.158|80.158|368.0|48|0|96|True|
|gather|40%|cell=64|40.105|40.122|40.122|186.5|1|0|86|True|
|gather|80%|cell=128|80.21|80.317|40.158|372.0|268|0|119|True|

Both incasts overload port 0. Incast uses 71 local sources and one remote.
Remote incast uses 24 sources on each of the other three IOs. Both have
the same demand trace. Neither establishes fairness among the senders.

The final two gather rows offer the same 64 B payload trace. A 64 B slot
at 40% and a 128 B slot at 80% give the same transaction arrival probability.
Compare payload rates rather than wire rates. The four 80% cases with 64 B
slots vary the two credit windows independently.

Parity drives only IO 0, so its
aggregate ceiling is 25%. Compare its two routes on the same random trace.
An undrained row means outstanding work remains. It cannot establish eventual
delivery. A drained finite trace cannot establish stability under sustained load.
These are regression experiments, not confidence intervals or silicon estimates.
The previous T1–T11 results used different service and rejection rules and are retired.

