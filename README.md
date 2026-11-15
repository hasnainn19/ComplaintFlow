# ComplaintFlow

An AI complaint-triage pipeline built on public CFPB consumer complaint data. Complaints flow through Kafka to a cheap baseline classifier; low-confidence cases go to an LLM, and anything still uncertain goes to a human review queue. Every decision is measured against real labels.

Full documentation (project overview, build phases and build specification): https://claude.ai/artifact/486t1VXKRPEzLoJNTaK7Xn
