# Running Cart-to-Kitchen / StapleStack Locally

This is the actual working path for standing up the full app (frontend + all
backend microservices + the recipe/cart AI agents) on a local machine,
without GKE. It uses **Minikube + Docker + kubectl + Helm** — not Skaffold,
which has a broken Helm-plugin installer on Windows (see Troubleshooting).

## What's actually running

| Piece | Tool |
|---|---|
| Container runtime | Docker Desktop |
| Kubernetes cluster | Minikube, `docker` driver (profile name `ctk`) |
| Image builds | `docker build`, using **minikube's own internal Docker daemon** so images don't need to be pushed to any registry |
| Deploy | `helm upgrade --install` directly against the `helm-chart/` in this repo (Skaffold is not used for deploy) |
| Access | `kubectl port-forward` to the `frontend-external` service |

Nothing here talks to GKE, Artifact Registry, or any cloud project — it's a
fully self-contained local stack. The Helm chart's default values *do*
reference `us-central1-docker.pkg.dev/google-samples/microservices-demo` for
the stock Online Boutique services (product catalog, cart, checkout,
currency, shipping, payment, ad, recommendation) — those get pulled from the
public registry once, same as any public image. Only the Staples-specific
services (frontend, recipeservice, cartadderagent, ingredientmatcheragent)
are built locally from this repo's source.

## Prerequisites

- Docker Desktop, running
- `minikube`, `kubectl`, `helm` on PATH
- This repo checked out

## Steps

### 1. Start the cluster

```powershell
minikube start -p ctk --driver=docker
minikube -p ctk status
```

If a profile named `ctk` already exists, just `minikube -p ctk start` (or
skip straight to step 2 if `status` already shows `Running`).

### 2. Point your shell's Docker CLI at minikube's internal daemon

This has to be done **in every new terminal** — it does not persist across
shells.

```powershell
$envOutput = & minikube -p ctk docker-env --shell powershell
$envOutput | Where-Object { $_ -match '^\$Env:' } | ForEach-Object { Invoke-Expression $_ }
docker info --format '{{.Name}}'   # must print "ctk", not "docker-desktop"
```

Do **not** trust `docker context show` here — it can still say `default`
even though `DOCKER_HOST` is correctly overridden. `docker info` is the
reliable check.

### 3. Build the four Staples-specific images

All four Dockerfiles expect to be built **from the repo root**, not from
inside their own service folder, because they `COPY` the shared `protos/`
directory:

```powershell
docker build -t frontend:v2               -f src/frontend/Dockerfile .
docker build -t recipeservice:v2          -f src/recipeservice/Dockerfile .
docker build -t cartadderagent:v2         -f src/cartadderagent/Dockerfile .
docker build -t ingredientmatcheragent:v2 -f src/ingredientmatcheragent/Dockerfile .
```

(`productcatalogservice` also builds from root the same way, but it's
usually unchanged from upstream and doesn't need a rebuild.)

### 4. Deploy with Helm

```powershell
helm upgrade --install ctk-boutique ./helm-chart -n boutique --create-namespace
```

Then point the new deployments at the images you just built and make sure
Kubernetes uses the local copy instead of trying to pull from a registry:

```powershell
kubectl set image deployment/frontend               server=frontend:v2               -n boutique
kubectl set image deployment/recipeservice           server=recipeservice:v2          -n boutique
kubectl set image deployment/cartadderagent          server=cartadderagent:v2         -n boutique
kubectl set image deployment/ingredientmatcheragent  server=ingredientmatcheragent:v2  -n boutique

kubectl rollout status deployment/frontend -n boutique
kubectl rollout status deployment/recipeservice -n boutique
kubectl rollout status deployment/cartadderagent -n boutique
kubectl rollout status deployment/ingredientmatcheragent -n boutique
```

### 5. Verify everything's healthy

```powershell
kubectl get pods -n boutique
```

Everything should show `Running` with low/zero restart counts.

### 6. Open the site

```powershell
kubectl port-forward svc/frontend-external 8080:80 -n boutique
```

Then browse to **http://127.0.0.1:8080**.

---

## Troubleshooting (specific to this environment)

These only matter if you're rebuilding on a machine behind a corporate
TLS-inspecting proxy (Zscaler) that breaks normal `go mod download` / `pip
install` / registry pulls — which is the situation this repo's Dockerfiles
are currently patched for.

- **Why not Skaffold?** Skaffold's Helm deploy step tries to install a Helm
  plugin via a filesystem symlink, which requires either Administrator
  rights or Windows Developer Mode — neither available here. `helm upgrade
  --install` does the same job directly and works fine.

- **`go mod download` hangs on `cloud.google.com/...` and
  `google.golang.org/...` imports.** These are Google-owned vanity-import
  domains that this network's proxy stalls on. `src/frontend/Dockerfile`
  works around it two ways:
  - A small local HTTP relay (embedded directly in the Dockerfile as a
    Python script) that fetches modules via `proxy.golang.org`'s fast
    zip-download protocol instead of slow full-repo git clones.
  - `replace` directives in `go.mod` redirecting the affected modules to
    their GitHub mirrors.

- **`pip install` fails with a self-signed-certificate error against
  pypi.org.** The Python base images (`python:3.11`, `python:3.11-slim`)
  need `/etc/pip.conf` with `trusted-host = pypi.org
  files.pythonhosted.org pypi.python.org` baked in. If a fresh pull of
  these base images loses that patch, reapply it:
  ```powershell
  docker run -d --name pip-patch python:3.11-slim sleep 300
  # write /etc/pip.conf into the container (e.g. via docker cp), then:
  docker commit pip-patch python:3.11-slim
  docker rm -f pip-patch
  ```
  Repeat for `python:3.11`.

- **`frontend` build fails with "unknown field AccountType" /
  "ExcludedIngredients" in generated proto code.** The checked-in
  `src/frontend/genproto/*.pb.go` files can drift from `protos/*.proto`.
  The Dockerfile regenerates them from source during the build (installs
  `protoc` via `apk`, and `protoc-gen-go`/`protoc-gen-go-grpc` via `go
  install`), so this should self-heal on rebuild — just make sure the build
  context is the repo root (step 3 above) so `protos/` is visible.

- **A service is `ImagePullBackOff` even though you just built it.** Check
  `imagePullPolicy` on the deployment:
  ```powershell
  kubectl get deployment <name> -n boutique -o jsonpath='{.spec.template.spec.containers[0].imagePullPolicy}'
  ```
  If it's `Always` (common when a deployment was ever created pointing at a
  `:latest` tag), `kubectl set image` alone won't fix it — you need an
  explicit patch:
  ```powershell
  kubectl patch deployment <name> -n boutique --type=json -p='[{"op":"replace","path":"/spec/template/spec/containers/0/imagePullPolicy","value":"Never"}]'
  ```
