# Decision log

Every change to a "starting value" from the spec's Decisions table, and every answered open question, gets a dated entry here: what changed and why. Newest first.

## 2026-11-16

- **Open question answered: sending to Kafka from FastAPI.** The API's endpoints are ordinary (sync) functions, which FastAPI runs in a thread pool, so the blocking confluent-kafka producer can be called directly; one producer is created at startup and shared, since it is thread-safe. Moving to async endpoints would need an async Kafka client and is not worth it at this traffic.
- **New setting: `LOG_FORMAT`** (`text` by default, `json` in Docker Compose). Workers log one line per message with `complaint_id`, `worker`, `outcome`, `latency_ms` and `attempt`, as required; JSON makes those fields searchable on a log platform, while text stays readable when running a worker by hand.
- **Integration tests run their own Kafka broker on fixed port 19092**, not a random port. Kafka must advertise its address before it starts, and looking up a random port after starting is unreliable on Docker Desktop for Windows. 19092 avoids clashing with the Docker Compose broker on 9092. The test broker uses the same `apache/kafka` image as Docker Compose.

## 2026-11-15

- **Model files are mounted into the baseline worker container from the local `models/` folder, not built into the image.** The trained models (about 300 MB) are not in git, so `docker compose up` mounts them read-only. This keeps the image small and lets a retrained model be used without a rebuild, but only works where the folder exists. **To change when deploying:** a hosted container will not have the folder, so the deployment phase must choose another way to supply the models (built into the image, or downloaded at startup from a release or storage bucket).
- **Routing rule (starting value): the baseline's answer is kept only if product and issue confidence both reach the threshold (0.80) and the product-issue pair was seen in training; everything else goes to the LLM.** This is the cautious choice: with today's model almost every complaint will go to the LLM, because issue confidence never reaches 0.80. The threshold, a separate issue threshold, or isotonic calibration will be decided with the evaluation results (see the entry below).
- **To revisit when tuning thresholds: routing on product confidence alone.** The baseline's issue confidence never reaches 0.80 on validation (it is underconfident: 0.73 confidence is right 98% of the time), and overall issue accuracy is 53%. Routing only on product confidence would let complaints through with weak issue predictions. The routing rule, the thresholds, and possibly the calibration method (isotonic instead of sigmoid) should be decided with the evaluation results rather than now. No change made yet.

## 2026-11-14

- **Open question answered: archive file format and headers.** Exports download as plain CSV with the 16 headers listed in `data/README.md`; the complaint text column is `Consumer complaint narrative`.
- **Data slice changed from 2024-01-01 to 2026-08-14, to 2026-01-01 to 2026-07-31** (starting value). The August 2026 export has text for 1 of 667,140 complaints, so August is excluded. January to July 2026 has 121,393 complaints with text, enough for roughly 97,000 training, 12,000 validation and 12,000 test complaints after the 80/10/10 date split, so 2024 and 2025 are not needed for now. They can be added later if a class turns out too small.
- **Project set up.** Python 3.12 and uv, per the spec (locked).
- **Event log is Kafka, not RabbitMQ** (locked in the spec): Kafka's replayable log lets the same complaints be re-run after a model or prompt change, and it adds a second messaging system alongside the RabbitMQ used in the Order Processing Platform.
- **Dependency versions:** added with `uv add` so uv resolves and pins the latest stable versions in `uv.lock`, rather than writing version numbers by hand.
