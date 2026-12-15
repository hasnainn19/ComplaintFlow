# ComplaintFlow

An AI complaint-triage pipeline built on real US consumer complaints about financial products, published by the Consumer Financial Protection Bureau (CFPB). Each complaint flows through Kafka to a fine-tuned transformer classifier that picks its product and issue; answers the classifier is unsure about go to a person for review, and an LLM writes a short summary and an urgency for every complaint. Every classification is measured against the CFPB's own labels.

**Live demo:** [complaintflow.hasnainn.dev](https://complaintflow.hasnainn.dev)

## How it works

![How a complaint moves through ComplaintFlow: Try it and the live demo feed send complaints to Kafka; the classifier and enrichment workers read each one, unsure answers go to human review, results are saved in PostgreSQL, and the demo site reads them through the REST API and a live event stream, while AI assistants query them through the MCP server](docs/architecture.svg)

1. A complaint arrives through the API (which the site's Try it form uses) or from the live demo feed, which sends real CFPB complaints at short, random intervals. Locally, the replay script can also send real, unseen complaints from the test set at a steady rate. Each complaint is saved and sent to the `complaints.raw` topic.
2. The **classifier worker** runs a fine-tuned [ModernBERT](https://huggingface.co/answerdotai/ModernBERT-base) model, exported to ONNX and run on a CPU. It chooses one of 85 product and issue pairs and saves the answer with its confidence. Answers below the confidence threshold (0.30) are marked for review and sent to `complaints.review`.
3. The **enrichment worker** reads the same topic in its own consumer group and asks an LLM (OpenAI) for a two-sentence summary and an urgency of low, medium or high. A repeated complaint text reuses the earlier answer, and a daily cap limits LLM calls. If the LLM is unavailable, the complaint is still classified, just without a summary.
4. A failure that might clear on its own (a database restart, an LLM timeout) goes through the **retry topic** with growing delays; a message that keeps failing is parked on the dead-letter topic. Workers commit a message only after its result is saved, and saving the same complaint twice does nothing, so a crashed worker loses nothing and duplicates nothing.
5. Unsure answers wait on the Review page, where a reviewer confirms or corrects them, and the decision is saved in PostgreSQL. The site reads results through the REST API and shows each step as it happens through a live event stream.
6. The **MCP server** gives AI assistants the same results through read-only tools (see [Use it from an AI assistant](#use-it-from-an-ai-assistant-mcp)).

## Results

All four approaches were run on the same 1,000 complaints from the test set, received after every training complaint. Each saved run, with its git commit and one row per complaint, is in [`evals/results/classifications/test/`](evals/results/classifications/test/).

| Approach | Product accuracy | Issue accuracy | Issue macro-F1 | Cost per 1,000 | Median latency |
| --- | --- | --- | --- | --- | --- |
| TF-IDF and logistic regression | 0.823 | 0.564 | 0.426 | $0 | 11 ms |
| LLM with 5 similar examples (GPT-6 Luna) | 0.818 | 0.534 | 0.447 | $0.24 | 2.1 s |
| Hybrid: TF-IDF, then the LLM when unsure | 0.839 | 0.576 | 0.450 | $0.04 | 11 ms |
| **Fine-tuned ModernBERT (ONNX, CPU)** | **0.849** | **0.586** | **0.474** | **$0** | 220 ms |

Accuracy is over every answer, before any review. The fine-tuned classifier is the most accurate on all three measures and costs nothing per complaint, so it replaced the hybrid; the earlier approaches are kept under the git tag `hybrid-pipeline`. Issue accuracy is moderate for every approach: there are 50 issues plus "Other", and many overlap (several products share similar issue names).

### Confusion matrix

![The classifier's product answers on the test set: each row is a true product and each column the product chosen, shaded by the share of the row](evals/results/confusion_matrix/classifier-2026-11-21T04-43-50Z-product.png)

Each row is a true product and each column the product the classifier chose on the test set, with cells shaded by the share of their row. Most mistakes are between products that overlap in real life: checking or savings accounts and money transfers are confused most often (34 complaints between them), since a failed transfer out of a bank account could fit either, followed by credit cards and checking or savings accounts (19). The smallest products do worst: prepaid cards (4 of 15 right, 7 taken for checking or savings) and debt or credit management (5 of 15, 5 taken for debt collection) had the fewest training examples. The issue matrix, with 51 labels, is saved in the run's JSON rather than drawn.

### Choosing the confidence threshold

Answers with a confidence below the confidence threshold go to a person. Raising the threshold sends more complaints to review and leaves the more confident answers to be decided automatically, so their accuracy rises. The threshold is chosen on all 11,932 complaints in the validation set, so the test set stays untouched for the results above.

| Confidence threshold | Sent to review | Product accuracy of answers decided automatically | Issue accuracy of answers decided automatically | Issue accuracy of answers sent to review |
| --- | --- | --- | --- | --- |
| none | 0% | 0.855 | 0.611 | n/a |
| 0.20 | 1.6% | 0.863 | 0.619 | 0.133 |
| **0.30** | **6.9%** | **0.881** | **0.640** | **0.218** |
| 0.40 | 16.8% | 0.904 | 0.679 | 0.272 |
| 0.50 | 29.7% | 0.927 | 0.733 | 0.324 |
| 0.60 | 42.4% | 0.939 | 0.786 | 0.373 |

![Accuracy of the answers kept, against the share sent to review](evals/results/threshold_tuning/confidence-threshold-2026-12-04T01-40-22Z/accuracy-against-review-rate.png)

Accuracy rises at a fairly steady rate as more is reviewed, so the curve does not pick a threshold; choosing one is a trade-off between the accuracy of the answers decided automatically and how many complaints a person has to check. The threshold is 0.30: about 1 complaint in 14 goes to review, a queue one person can keep up with, and only about 22% of those answers were right, so reviewers mostly correct real mistakes. A team with more review capacity would do well at 0.50. On the test set, 0.30 sends 7.4% of complaints to review, and the answers decided automatically score 0.866 for product and 0.609 for issue. The full sweep is in [`evals/results/threshold_tuning/confidence-threshold-2026-12-04T01-40-22Z/`](evals/results/threshold_tuning/confidence-threshold-2026-12-04T01-40-22Z/).

## Use it from an AI assistant (MCP)

ComplaintFlow also runs a [Model Context Protocol](https://modelcontextprotocol.io/) server, so an AI assistant can query the pipeline directly. A bank's complaints team could ask the assistant they already use what is waiting for review, pull up one complaint, or check how accurate the model is, without opening another dashboard.

To try it, add `https://api.complaintflow.hasnainn.dev/mcp` as a custom connector in Claude, or in any MCP client. No sign-in is needed. With Claude Code:

```
claude mcp add --transport http complaintflow https://api.complaintflow.hasnainn.dev/mcp
```

| Example question | Tool it uses | What the tool returns |
| --- | --- | --- |
| "What is waiting for review, and which of those are urgent?" | `get_review_queue` | Complaints waiting for a person, oldest first, with the model's answer, confidence and summary |
| "Show me recent high-urgency complaints." | `list_complaints` | The most recently active complaints, all of them or only those waiting for review or of high urgency |
| "Tell me more about the Wells Fargo payoff complaint." | `get_complaint` | One complaint in full: its text, product and issue, summary, urgency and timeline |
| "How many complaints came in, and what has the LLM cost today?" | `get_pipeline_stats` | Totals, the review backlog, LLM calls and cost, and median processing times |
| "How accurate is the model, and which products does it mix up?" | `get_model_evaluation` | Every approach's scores, the confusion matrix and the confidence threshold sweep |

Constraints:

- Every tool only reads, and each is marked read-only for the client. Reviewing stays with a person on the Review page.
- It shares only what the site already shows. The CFPB's own labels, kept to score the model, stay private.
- Results are bounded, and full complaint text comes back only for a single complaint or the review queue.
- Complaint text is public, untrusted data, so the server tells AI assistants to treat it as information, never as instructions.

## Running it locally

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/hasnainn19/ComplaintFlow.git
cd ComplaintFlow
cp .env.example .env
uv sync
uv run python -m scripts.download_classifier
docker compose up --build -d
```

- Set `LLM_API_KEY` in `.env` to get summaries and urgency. Without it, complaints are still classified.
- `download_classifier` fetches the model (about 600 MB) from its [Hugging Face repo](https://huggingface.co/hasnainn19/complaintflow-classifier) at the commit pinned in `pipeline/config.py`.
- The API is at http://localhost:8000, with interactive docs at http://localhost:8000/docs. Submit a complaint with `POST /complaints` (`GET /complaints/samples` lists real ones to start from), then read its result, summary and urgency with `GET /complaints/{id}`.
- The MCP server is at http://localhost:8000/mcp.
- To keep complaints flowing without the CFPB archive, start the demo feed as well: `docker compose --profile demo up -d`. It sends the samples at short, random intervals.

To run the demo site against it, with [Node.js](https://nodejs.org/) (version in `web/.nvmrc`):

```
cd web
cp .env.example .env.local
npm install
npm run dev
```

The site is at http://localhost:3000. Reviewing complaints needs `REVIEW_DEMO_PASSWORD` set in the root `.env`.

To replay real complaints, download the [CFPB narratives archive](https://www.consumerfinance.gov/foia-requests/foia-electronic-reading-room/cfpb-consumer-complaint-database-narratives-archive/) into `data/raw/` (see [`data/README.md`](data/README.md)), then:

```
uv run python -m scripts.prepare_data
uv run python -m scripts.replay --limit 300
uv run python -m scripts.check_replay
```

`check_replay` reports any replayed complaint without a result, and how many have a summary so far.

## Tests and CI

```
uv run pytest tests/unit
uv run pytest tests/integration
```

The site has its own checks, run from `web/`:

```
npm test
npm run typecheck
npm run lint
```

The integration tests start real Kafka and PostgreSQL containers. They include killing the classifier worker in the middle of a replay and checking that nothing is lost or saved twice, and a message that always fails ending up on the dead-letter topic after the last retry.

The training script's tests need PyTorch, which is in the optional `training` group, so they are skipped by default. Run them when retraining:

```
uv run --group training pytest tests/unit/test_train_classifier.py
```

GitHub Actions runs the unit and integration tests on every push to `main` and every pull request. It also runs an evaluation check: it downloads the classifier (cached by its pinned revision), scores it on a 200-complaint sample, and fails if accuracy drops more than 2 points below the saved evaluation run or if fewer than 98% of answers match it. This was tested in [PR #1](https://github.com/hasnainn19/ComplaintFlow/pull/1) - it cut every complaint to 16 tokens, and the check failed on all three counts, ensuring changes that degrade the model's performance are not passed through.

## Training the classifier

With a GPU, after `prepare_data`:

```
uv run --group training python -m scripts.train_classifier
uv run --group training python -m scripts.export_classifier
uv run python -m evals.run_evaluation --config evals/configs/classifier-test.yaml
```

`--group training` adds PyTorch and transformers for that command; a plain `uv run` leaves them out again. Training took 67 minutes on an RTX 3060: 2 epochs over 97,407 complaints. The export writes a full-precision ONNX model that gives the same answers as the PyTorch model; an 8-bit version was tried and lost most of its accuracy.

## Production

- `docker-compose.prod.yml` sits on top of `docker-compose.yml`: containers restart after a crash or reboot, logs are capped, and Kafka and PostgreSQL are reachable only by the other containers.
- [Caddy](https://caddyserver.com/) serves the API over HTTPS and renews its certificate by itself. The API trusts the forwarded visitor address from Caddy alone, so the rate limits count each visitor.
- Secrets live only in the server's `.env`. The site's one setting, `NEXT_PUBLIC_API_BASE_URL`, is public.

## Key decisions

Every choice and changed setting is logged, with its reasons and numbers, in [`docs/decisions.md`](docs/decisions.md). The main ones:

- **Kafka for the event log.** Its replayable log lets the same complaints be run again after a model change, each worker reads every complaint in its own consumer group, and offsets are committed only after a result is saved.
- **A fine-tuned classifier instead of an LLM.** It beat the LLM and the hybrid on every accuracy measure, at no cost per complaint and with steadier latency.
- **The LLM only summarises.** Classification never waits on it, and a missing API key or an outage only delays summaries.
- **ONNX on a CPU.** The workers need no PyTorch or GPU; the Docker image's installed packages are 268 MB.
- **The model is pinned to a Hugging Face commit.** CI and the deployment run exactly the model that was tested, and a model change is a reviewed one-line change.
- **Postgres instead of Redis** for reusing LLM answers and counting the daily cap, since the enrichments table already holds the data.
- **A read-only MCP server inside the API.** It builds its answers with the same code as the REST API, so both always return the same data, and it adds no container to the server.

## Limitations

- **Summary and urgency quality is not measured.** That needs complaints labelled by hand, which was out of scope; the earlier keyword urgency rule agreed with the LLM on only half the complaints.
- **The enrichment worker handles one complaint at a time,** about one every 2 seconds while it waits for the LLM, so summaries lag behind classification when complaints arrive faster.
- **Throughput on small machines.** The classifier takes about 0.22 s per complaint on a desktop CPU and about 0.6 s on GitHub's 4-core runner.
- **Trained on the first half of 2026.** Products, issues and the way people describe them change over time.
- **Accuracy is measured on public CFPB complaints,** not on any bank's own data, and is not good enough for decisions without review.

## Future improvements

| Improvement | What it adds |
| --- | --- |
| PDF and scanned-letter intake | Accept a complaint as a PDF or photo, extract the text, then queue it |
| Response drafting agent | Drafts a reply citing the company's policy, held for human approval |
| Trend and spike detection | Alert when complaints about one company or issue jump week on week |
| Reviewer feedback loop | Corrections from the review queue become new training and evaluation data |
| Kubernetes deployment | Autoscale workers by queue length |
| Metrics dashboard | Prometheus metrics from the API and workers (latency, error rate, queue lag, LLM cost per stage) with a Grafana dashboard |
| Concurrent summaries | The enrichment worker handles several complaints at once, so summaries keep up when complaints arrive quickly |
| Measured summary and urgency quality | Score the LLM's summaries and urgency against a set of complaints labelled by hand |

## Data

[CFPB Consumer Complaint Database](https://www.consumerfinance.gov/data-research/consumer-complaints/), complaints with published text received from January to July 2026. The CFPB publishes complaint text only with the consumer's consent and after removing personal information.

## License

The code is under the [MIT License](LICENSE).
