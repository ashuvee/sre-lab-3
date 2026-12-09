# SRE Lab 3 — Application tracing

Generate application traces in a K3d cluster. Collect traces with OpenTelemetry, store them in Tempo, and view them in Grafana.

**Result:** Trace ingestion, retrieval and Grafana visualization.

## Architecture

```mermaid
flowchart TD
    U[HTTP client] -->|8080| A
    subgraph K[K3d: sre-lab]
        subgraph D[Namespace: demo]
            A[Tiny Python app]
        end
        subgraph M[Namespace: monitoring]
            O[OTel Collector] -->|OTLP gRPC 4317| T[Tempo]
            G[Grafana] -->|HTTP query 3200| T
            T --- P[(2 GiB PVC)]
            G --- Q[(1 GiB PVC)]
        end
        A -->|OTLP HTTP 4318| O
    end
    B[Browser] -->|Port-forward 3000 to 80| G
```

```mermaid
sequenceDiagram
    participant C as HTTP client
    participant A as Tiny app
    participant O as Collector
    participant T as Tempo
    participant G as Grafana
    C->>A: GET /
    Note over A: Generate span and trace ID
    A->>O: POST /v1/traces
    O-->>A: HTTP response
    A-->>C: Trace ID
    O->>T: Export batch via gRPC
    G->>T: Query trace ID or TraceQL
    T-->>G: Trace data
```

## Environment

| Item | Verified version or capacity |
|---|---|
| Codespace | 4 CPU cores, 15 GiB RAM |
| K3d | 5.9.0 |
| K3s | v1.35.5+k3s1 |
| Helm | 4.3.1 |
| Tempo | Chart 3.2.1 / App 3.1.1 |
| Collector | Chart 0.184.3 / App 0.166.0 |
| Grafana | Chart 14.8.0 / App 13.4.0 |

## Installation

Run from the repository root in a Codespace with Docker, kubectl and Helm installed.

```bash
curl -s https://raw.githubusercontent.com/k3d-io/k3d/main/install.sh | bash
k3d cluster create sre-lab --servers 1 --agents 0
kubectl get nodes -o wide
kubectl get pods -A
kubectl get storageclass
```

Wait for system pods to become ready. The single server also runs application workloads. The default storage class is `local-path`.

```bash
helm repo add grafana-community https://grafana-community.github.io/helm-charts
helm repo add open-telemetry https://open-telemetry.github.io/opentelemetry-helm-charts
helm repo update
helm upgrade --install tempo grafana-community/tempo \
  --version 3.2.1 -n monitoring --create-namespace \
  -f helm-values/tempo-values.yaml --wait --timeout 5m
helm upgrade --install otel-collector open-telemetry/opentelemetry-collector \
  --version 0.184.3 -n monitoring \
  -f helm-values/otel-values.yaml --wait --timeout 5m
```

Build and deploy the sample application. It uses only the Python standard library.

```bash
kubectl create namespace demo
docker build -t tracing-demo:v1 demo-app/
k3d image import tracing-demo:v1 -c sre-lab
kubectl create deployment tiny-app --image=tracing-demo:v1 -n demo
kubectl expose deployment tiny-app --port=8080 -n demo
kubectl rollout status deployment/tiny-app -n demo
helm upgrade --install grafana grafana-community/grafana \
  --version 14.8.0 -n monitoring \
  -f helm-values/grafana-values.yaml --wait --timeout 5m
```

## Helm values

CPU requests reserve scheduling capacity. Memory requests guide scheduling. CPU limits restrict CPU use. Memory limits can cause container termination if exceeded. Resource values are initial lab settings, not load-test results.

### [Tempo](helm-values/tempo-values.yaml)

| Key | Value | Purpose |
|---|---|---|
| `replicas` | 1 | Run one Tempo instance. |
| `tempo.reportingEnabled` | false | Disable usage reporting. |
| `tempo.retention` | 24h | Set trace retention. |
| `tempo.resources.requests.cpu` | 200m | Request 0.2 CPU. |
| `tempo.resources.requests.memory` | 512Mi | Request 512 MiB. |
| `tempo.resources.limits.cpu` | 1000m | Limit to one CPU. |
| `tempo.resources.limits.memory` | 2Gi | Limit memory to 2 GiB. |
| `tempo.storage.trace.backend` | local | Store traces on local storage. |
| `persistence.enabled` | true | Create persistent storage. |
| `persistence.storageClassName` | local-path | Use K3s local storage provisioner. |
| `persistence.size` | 2Gi | Request a 2 GiB volume. |
| `service.type` | ClusterIP | Expose Tempo inside the cluster. |

Default OTLP receivers: gRPC 4317 and HTTP 4318. Query API: 3200. Other default receivers remain enabled.

### [OpenTelemetry Collector](helm-values/otel-values.yaml)

| Key | Value | Purpose |
|---|---|---|
| `mode` | deployment | Run as a Deployment. |
| `replicaCount` | 1 | Run one Collector pod. |
| `fullnameOverride` | otel-collector | Set a stable resource name. |
| `image.repository` | otel/opentelemetry-collector | Use the core Collector image. |
| `command.name` | otelcol | Start the core Collector binary. |
| `resources.requests.cpu` | 100m | Request 0.1 CPU. |
| `resources.requests.memory` | 128Mi | Request 128 MiB. |
| `resources.limits.cpu` | 500m | Limit to 0.5 CPU. |
| `resources.limits.memory` | 512Mi | Limit memory to 512 MiB. |
| `config.receivers.jaeger` | null | Remove default Jaeger receiver. |
| `config.receivers.zipkin` | null | Remove default Zipkin receiver. |
| `config.receivers.prometheus` | null | Remove default Prometheus receiver. |
| `config.exporters.debug` | null | Remove default debug exporter. |
| `config.exporters.otlp_grpc/tempo.endpoint` | tempo.monitoring.svc.cluster.local:4317 | Send traces to Tempo via gRPC. |
| `config.exporters.otlp_grpc/tempo.tls.insecure` | true | Use unencrypted gRPC for this lab. |
| `config.service.pipelines.logs` | null | Remove logs pipeline. |
| `config.service.pipelines.metrics` | null | Remove metrics pipeline. |
| `config.service.pipelines.traces.receivers` | [otlp] | Receive OTLP traces. |
| `config.service.pipelines.traces.processors` | [memory_limiter, batch] | Control memory, then group spans for export. |
| `config.service.pipelines.traces.exporters` | [otlp_grpc/tempo] | Export to Tempo. |
| `ports.jaeger-compact.enabled` | false | Disable Jaeger compact port. |
| `ports.jaeger-thrift.enabled` | false | Disable Jaeger Thrift port. |
| `ports.jaeger-grpc.enabled` | false | Disable Jaeger gRPC port. |
| `ports.zipkin.enabled` | false | Disable Zipkin port. |
| `service.type` | ClusterIP | Expose Collector inside the cluster. |

Inherited settings: OTLP ports 4317 and 4318; memory limiter checks every 5s, hard limit 409 MiB, spike allowance 128 MiB (observed logs). Batch processor uses chart defaults. Internal Collector metrics remain enabled; application metrics pipeline is disabled.

### [Grafana](helm-values/grafana-values.yaml)

| Key | Value | Purpose |
|---|---|---|
| `replicas` | 1 | Run one Grafana instance. |
| `resources.requests.cpu` | 100m | Request 0.1 CPU. |
| `resources.requests.memory` | 128Mi | Request 128 MiB. |
| `resources.limits.cpu` | 500m | Limit to 0.5 CPU. |
| `resources.limits.memory` | 512Mi | Limit memory to 512 MiB. |
| `persistence.enabled` | true | Preserve Grafana data on a volume. |
| `persistence.type` | pvc | Use a PersistentVolumeClaim. |
| `persistence.storageClassName` | local-path | Use local storage. |
| `persistence.size` | 1Gi | Request a 1 GiB volume. |
| `service.type` | ClusterIP | Expose Grafana inside the cluster. |
| `service.port` | 80 | Set Service port. |
| `service.targetPort` | 3000 | Forward to Grafana container port. |
| `datasources.datasources.yaml` | provisioning file | Define data sources at startup. |
| `apiVersion` | 1 | Set provisioning schema version. |
| `name` | Tempo | Set display name. |
| `type` | tempo | Select Tempo plugin. |
| `uid` | tempo | Set stable data source identifier. |
| `access` | proxy | Send queries through Grafana server. |
| `url` | http://tempo.monitoring.svc.cluster.local:3200 | Set Tempo query endpoint. |
| `isDefault` | true | Select Tempo by default. |
| `editable` | false | Prevent GUI edits to provisioned data source. |

The last eight data source fields are under `datasources.datasources.yaml.datasources[0]` (with `apiVersion` at the file root).

## Generate and view traces

Run each port-forward in a separate terminal.

```bash
kubectl port-forward svc/tiny-app 8080:8080 -n demo
kubectl port-forward svc/tempo 3200:3200 -n monitoring
kubectl port-forward svc/grafana 3000:80 -n monitoring
```

In another terminal:

```bash
TRACE_ID=$(curl -fsS http://localhost:8080/)
echo "$TRACE_ID"
sleep 5
curl -fsS "http://localhost:3200/api/traces/$TRACE_ID" | python3 -m json.tool
kubectl get secret grafana -n monitoring -o jsonpath='{.data.admin-password}' | base64 -d
echo
```

Open Grafana on forwarded port 3000. Keep the port private. Sign in as `admin` with the generated password. Open Explore, select Tempo, enter the trace ID and run the query.

Generate more traces:

```bash
for i in $(seq 1 20); do curl -fsS http://localhost:8080/; echo; done
```

### TraceQL: service search

```traceql
{ resource.service.name = "tiny-app" }
```

![Service search results](screenshots/traceql-service.webp)

### TraceQL: duration filter

```traceql
{ resource.service.name = "tiny-app" && duration > 100ms }
```

![Duration filter results](screenshots/traceql-duration.webp)

### Trace ID lookup

Verified trace ID: `89f4b82226c8466035df98d1f04a0254`

![Trace waterfall](screenshots/trace-waterfall.webp)

One server span, `GET /`, status OK, duration 100.11 ms. The application adds a 100 ms delay. The span measures simulated work, not total HTTP response time. Grafana rounds the duration in search results.

## Verification results

```bash
helm list -n monitoring
kubectl get pods,svc,pvc -n monitoring
kubectl get pods,svc -n demo
kubectl top pods -A
```

| Workload | Ready | Restarts | CPU | Memory |
|---|---|---:|---:|---:|
| Grafana | 1/1 | 0 | 9m | 387Mi |
| Collector | 1/1 | 0 | 3m | 23Mi |
| Tempo | 1/1 | 0 | 8m | 81Mi |
| Tiny app | 1/1 | 0 | 2m | 15Mi |
| Total | 4/4 | 0 | 22m | 506Mi |

Both PVCs were Bound (Grafana 1Gi, Tempo 2Gi). All three Helm releases were deployed. These are observed values, not peak usage or capacity guarantees.

## Scope

Single-node lab; no high availability. Local PVCs are not backups or guaranteed disk quotas. Persistence across restarts was not tested. The sample sends one manually encoded OTLP span per request; it does not use an SDK or propagate context across services. The base image tag is not digest-pinned. The supplied configuration is reconstructed from the lab commands; the package was not redeployed independently.
