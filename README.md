# An AI Call Center

**A voice agent that answers the phone for many companies, follows each company's process, and
turns every call into analytics.** Self-hosted speech models on laptop GPUs, gRPC microservices,
an event-driven data platform, all deployed from git onto a three-machine Kubernetes cluster.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![WebRTC](https://img.shields.io/badge/WebRTC-audio-333333?logo=webrtc&logoColor=white)
![gRPC](https://img.shields.io/badge/gRPC-streams-244c5a)
![Kafka](https://img.shields.io/badge/Kafka-events-231F20?logo=apachekafka&logoColor=white)
![Spark](https://img.shields.io/badge/Spark-Delta_Lake-E25A1C?logo=apachespark&logoColor=white)
![Kubernetes](https://img.shields.io/badge/k3s-3_nodes-FFC61C?logo=k3s&logoColor=black)
![Argo CD](https://img.shields.io/badge/Argo_CD-GitOps-EF7B4D?logo=argo&logoColor=white)

<p align="center">
  <img src="assets/readme/demo-call.gif" alt="A caller asks where their parcel is; the agent looks it up, the caller interrupts and reschedules the delivery" width="860">
</p>

---

## In numbers

| | |
| --- | --- |
| **1.6 s** | from the end of the caller's sentence to the first word of the reply |
| **197 ms** | to transcribe half a second of audio, on a 4 GB laptop GPU |
| **0** | cloud speech APIs: speech-to-text and text-to-speech are self-hosted |
| **3 machines** | one k3s cluster over a VPN, deployed from git by Argo CD |
| **22 event types** | per call, on Kafka, feeding 17 Delta Lake tables |
| **450+ tests** | across the voice, platform and data code, run by 7 GitLab child pipelines |

---

## Architecture

<p align="center">
  <img src="assets/readme/architecture.svg" alt="Architecture: audio plane, text plane and data plane, plus the tenant platform" width="100%">
</p>

The design decisions that shaped everything else:

- **Audio and decisions are separate services.** The media edge owns all audio (WebRTC in, Whisper
  and Magpie on the GPU). The orchestrator only ever sees text, over one gRPC stream per call, so
  it can be redeployed during the day without cutting a live call.
- **The LLM can't skip the process.** Each company's flow is declared in YAML. The orchestrator
  will not call a tool until the required details (a shipment ID, a phone number) are collected
  and valid, so the model never invents a delivery date for a parcel nobody identified.
- **The call path never waits for analytics.** Calls publish Protobuf events to Kafka without
  blocking. When the data machine was switched off for days, calls kept working.
- **Privacy is in the schema.** Every event field declares its personal-data class. The lake
  ingestion drops personal fields and hashes identifiers before anything is stored.
- **Placement follows the call.** Everything a call turn touches runs on one GPU machine; the
  company portal and the data stack live on the other two.

### How a call works

1. The browser streams the microphone over **WebRTC** to the **media edge**.
2. The edge streams 16 kHz audio to **speech-to-text** (`SpeechToText.Transcribe`, a gRPC
   bidirectional stream) and gets partial and final transcripts back.
3. The final text goes to the **orchestrator** (`Orchestrator.Session`), which finds the caller's
   intent and where they are in the company's flow.
4. It searches the company's documents (**pgvector**), calls the company's **MCP tool server**
   when the flow allows it, and asks the **LLM** for the wording.
5. The reply streams back clause by clause; each clause goes to **text-to-speech** and plays
   while the rest is still being generated.
6. If the caller talks over the agent, playback stops at once (barge-in).

---

## Screenshots

| Live call | Each company's process, enforced |
| --- | --- |
| ![Call console](assets/readme/call.png) | ![The orchestrator rejects an invalid shipment ID and asks again](assets/readme/process.png) |
| **One platform, three companies** | **Documents become answers** |
| ![Three companies with different tools and languages](assets/readme/tenants.png) | ![Tenant portal: uploaded documents and their ingestion status](assets/readme/documents.png) |
| **Every call becomes data** | **Insights for each company** |
| ![Events flow from calls through Kafka and Spark into Delta Lake](assets/readme/events.png) | ![Insights page: calls, escalations, sentiment, unanswered questions](assets/readme/insights.png) |

---

## What's inside

| Area | Services | Built with |
| --- | --- | --- |
| **Voice** | [`media-edge`](services/media-edge), [`stt`](services/stt), TTS, [`orchestrator`](services/orchestrator), [`mcp-servers`](services/mcp-servers) | aiortc, gRPC, Simul-Whisper, NVIDIA Magpie TTS, Groq (Qwen3), Model Context Protocol |
| **Tenant platform** | [`tenant-portal`](tenant-portal) (React), [`tenant-portal` API](services/tenant-portal), [`documents`](services/documents), [`ingestion`](services/ingestion) | Django, JWT (RS256), TOTP 2FA, MongoDB, Postgres + pgvector, bge-m3 embeddings |
| **Data platform** | [`data/`](data), [`sentiment`](services/sentiment), [`insights`](services/insights) | Protobuf + Schema Registry, Kafka, Spark, Delta Lake on SeaweedFS, Airflow, Great Expectations, FastAPI |
| **Platform engineering** | [`deploy/k3s`](deploy/k3s), [`deploy/argocd`](deploy/argocd), [`ci/`](ci) | k3s, kustomize, Argo CD, Tailscale, GitLab CI, Trivy, buf |

**Three demo companies** run on the same code, configured only by YAML in [`tenants/`](tenants):

| Company | Language | Shows |
| --- | --- | --- |
| **Acme Delivery** | English | An enforced process: no shipment status until a valid 10-character ID is given. Tools: `lookup_shipment`, `reschedule_delivery`. |
| **SwiftNet ISP** | English | A phone number read aloud, and one tool leading to four different conversations depending on the line's status. |
| **Maison Verte** | French | No tools: answers only from the company's documents, with the whole pipeline in French. |

Any other company can sign up on the portal, upload its documents and be called the same day.

---

## The data platform

Every call emits typed events (`CallStarted`, `UtteranceTranscribed`, `KnowledgeSearched`,
`ToolInvoked`, `EmotionClassified`, …) defined once in
[`events.proto`](data/proto/aicallcenter/events/v1/events.proto).

- **Kafka**, keyed by call so each call's events stay in order, with a Schema Registry set to
  backward-transitive compatibility. CI runs `buf breaking` on every merge request.
- **Bronze → silver → gold** Delta tables on SeaweedFS (S3 API), built by Spark and scheduled by
  Airflow every 15 minutes. Quality checks run between layers; a critical failure stops the run.
- **At-least-once delivery, counted once**: every event has an ID, and silver keeps the first copy.
- **Sentiment**: an XLM-RoBERTa model fine-tuned on synthetic calls labels each caller sentence
  with one of seven emotions.
- **Insights**: gold tables are published to Postgres and served by an API that only ever returns
  the logged-in company's rows.

A notebook in [`data/notebooks`](data/notebooks) walks through every layer of the lake.

---

## Deployment

One k3s cluster over a Tailscale VPN. Each machine has a role label, and every service declares
which one it needs.

| Node | Hardware | Runs |
| --- | --- | --- |
| **voice** (control plane) | RTX 3050 laptop GPU | media edge, speech-to-text, text-to-speech, orchestrator, document search, tool servers, Postgres |
| **platform** | no GPU | web portal, auth service, documents, ingestion, MongoDB |
| **data** | RTX 5070 desktop | Kafka, Spark, Airflow, SeaweedFS, sentiment model, Insights API |

The manifests are plain YAML in seven kustomize layers (31 manifests, 71 Kubernetes objects).
**Argo CD** keeps the cluster equal to [`deploy/k3s`](deploy/k3s), and GitLab CI lints, type-checks,
tests, builds and scans every service, with a child pipeline per service.

---

## Getting started

The core app (voice, portal, documents, search) runs as one Compose stack:

```bash
scripts/core-setup.sh     # keys and local secrets, once
scripts/core-up.sh        # build and start everything, wait for health checks
scripts/core-check.sh     # check every service-to-service call
```

Then open **http://localhost:8082**, pick a company and press *Call*. Ask Acme about shipment
`AC1199Z044`.

You need Linux, Docker with Compose and the NVIDIA Container Toolkit, an NVIDIA GPU with 4 GB or
more, and a [Groq](https://groq.com) API key in `.env`.

The data platform has its own stack:

```bash
docker compose -f data/docker-compose.yml --profile all up -d --wait
data/setup.sh             # topics, schemas, lake bucket
```

For the cluster, see [`deploy/k3s`](deploy/k3s) and [`deploy/argocd`](deploy/argocd).

---

## Repository layout

```
services/        media-edge, stt, orchestrator, mcp-servers, tenant-portal (API), documents,
                 ingestion, sentiment, insights
tenant-portal/   the company portal (React)
tenants/         company configs (YAML), fixtures and knowledge documents
data/            event schema, Kafka, Spark jobs, Airflow DAG, quality checks, serving, notebooks
deploy/          Compose stack, k3s layers, Argo CD
spikes/          one-question experiments with measured results
ci/              shared GitLab CI templates
```

The [`spikes/`](spikes) folder shows how the design was reached. For example, the
[WebRTC spike](spikes/webrtc-audio) found a default STUN setting that added 5 s to every call
setup (5137 ms → 141 ms), and the [Magpie spike](spikes/magpie-tts) showed the TTS model does not
stream, which is why replies are spoken clause by clause.

---

## Team

Built by **Souha Belaam**, **Dhia Jebali**, **Mahdy Merdacy** and **Imen Sahri**.

Development happens on GitLab; branching and commit conventions are in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Acknowledgements

[Simul-Whisper](https://github.com/backspacetg/simul_whisper) for streaming Whisper inference,
[NVIDIA NeMo](https://github.com/NVIDIA/NeMo) for the Magpie TTS model and
[aiortc](https://github.com/aiortc/aiortc) for WebRTC in Python.
