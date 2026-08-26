# Running This App Locally — A Guide If You've Never Touched Docker/Kubernetes

If `LOCAL_DEPLOYMENT.md` reads like a foreign language, start here instead.
This explains *what each tool actually is* and *why we need it*, before
walking through the same steps with that context in place.

---

## 1. The big picture

This project (StapleStack / Cart-to-Kitchen) isn't one program — it's about
14 small programs ("microservices") that each do one job and talk to each
other over the network: one handles the product catalog, one handles the
shopping cart, one handles checkout, one generates AI recipe/kit
suggestions, one matches ingredients to products, and so on. The frontend
website is just one of these 14 — it's the one your browser talks to, and
it calls all the others behind the scenes.

Running "the app" locally means running all 14 of these at once, on your
own laptop, wired together the same way they'd be wired together in the
cloud — just without actually using the cloud.

That's the whole problem these tools solve: **how do you package 14 little
programs and run them all, networked together, on one machine?**

---

## 2. The four tools, explained without jargon

### Docker — packages a program into a box ("container")

Normally, if you want to run someone else's code, you need to install
whatever programming language it's written in, the right version of it, all
its dependencies, etc. That's a pain, and it's *especially* a pain when
you have 14 different programs, possibly in different languages (this repo
mixes Go and Python), each with their own dependencies.

**Docker solves this by packaging a program together with everything it
needs to run — into a single file called an "image".** Think of an image
like a shipping container: it doesn't matter what's inside or what ship
carries it, it just runs the same way everywhere.

- **`docker build`** — turns your source code into an image (following a
  recipe file called a `Dockerfile`).
- **A "container"** — a running instance of an image. You can run the same
  image many times, each one is a separate container.
- **Docker Desktop** — the actual program on your machine that knows how to
  build images and run containers.

In this repo, each of the 4 Staples-specific services (`frontend`,
`recipeservice`, `cartadderagent`, `ingredientmatcheragent`) has its own
`Dockerfile` describing how to package it.

### Kubernetes — runs a bunch of containers together and keeps them alive

Docker can run *one* container. But we have 14 services that need to run
*at the same time*, find each other on the network, restart automatically
if one crashes, and so on. That coordination job is what **Kubernetes**
does. You describe what you want ("run 1 copy of the frontend, 1 copy of
the recipe service, ...") and Kubernetes makes it happen and keeps it that
way.

A few Kubernetes words you'll see everywhere:

| Term | What it means |
|---|---|
| **Pod** | The smallest unit Kubernetes runs — basically "one running container" |
| **Deployment** | A rule saying "keep N copies of this pod running, and here's which image to use" |
| **Service** | A stable network address other pods (or you) can use to reach a deployment, even as individual pods get replaced |
| **Namespace** | A folder for grouping related things — everything in this app lives in a namespace called `boutique` |

### Minikube — a real (tiny) Kubernetes cluster, running on your laptop

Kubernetes is normally a cluster of many real servers. You don't have
that — you have one laptop. **Minikube spins up a real, working Kubernetes
cluster inside a single container/VM on your machine**, so you get the real
thing without needing actual server hardware. We gave our cluster the name
`ctk` (short for "Cart to Kitchen") — that's just a label so you can have
more than one minikube cluster around if you want.

### kubectl — the remote control for talking to Kubernetes

Once minikube is running a cluster, **`kubectl`** is the command-line tool
you use to tell it what to do and ask it questions: "what pods are
running?", "show me the logs for this one", "switch this deployment to a
new image", etc. Every `kubectl` command in the runbook is just asking or
telling the cluster something.

### Helm — a template/installer for "here's the whole app, deploy it"

You *could* hand-write 14 separate Kubernetes config files (one per
service) and apply them one at a time. That's tedious and error-prone.
**Helm packages a whole set of related Kubernetes resources — all 14
services, their settings, how much memory each gets, etc. — into one
"chart"** (that's the `helm-chart/` folder in this repo), so you can stand
up or update the entire app with a single command.

---

## 3. How they stack on top of each other

```
Your laptop
 └─ Docker Desktop                    (runs containers)
     └─ Minikube                      (a Kubernetes cluster, running as containers)
         └─ kubectl talks to it       (your remote control)
             └─ Helm chart deploys    (installs all 14 services in one shot)
                 └─ 14 pods running   (frontend, cartservice, recipeservice, ...)
                     └─ port-forward  (opens a door from your browser to the frontend pod)
```

One detail worth calling out because it trips people up: **Docker Desktop
and Minikube each have their own separate, independent Docker "storage."**
When you `docker build` an image normally, it lands in Docker Desktop's
default storage. But Kubernetes-inside-minikube can't see that — it has
its *own* internal Docker daemon. So there's a step where we point our
terminal's `docker` command specifically at minikube's internal daemon
before building, so the images land where the cluster can actually find
them (see `LOCAL_DEPLOYMENT.md` step 2). If you skip that step, you'll
build an image successfully but Kubernetes will say it can't find it — that
confused mismatch is one of the most common issues you'll hit.

---

## 4. What "deploying" actually did, step by step

1. **`minikube start -p ctk`** — boots up the mini Kubernetes cluster.
   (Takes a minute or two the first time.)

2. **Point Docker at minikube's daemon** — so the next step's images land
   inside the cluster, not on your regular Docker Desktop.

3. **`docker build ...` for each of the 4 services** — packages the actual
   application code (Go for the frontend, Python for the three AI
   agents/services) into images. This is where the app's *code* becomes
   something Kubernetes can run.

4. **`helm upgrade --install`** — hands the whole `helm-chart/` folder to
   Kubernetes and says "make the cluster look like this": 14 deployments,
   14 services, the right settings for each.

5. **`kubectl set image ...`** — tells specific deployments (the 4 we just
   rebuilt) to use the new image instead of whatever they had before. This
   is how you push an update after changing code, without tearing
   everything down and starting over.

6. **`kubectl get pods`** — asks Kubernetes "how's it going?" You want to
   see every pod say `Running` with a low restart count. If something says
   `CrashLoopBackOff`, that pod's program is crashing repeatedly — the fix
   is almost always `kubectl logs <pod-name> -n boutique` to see why.

7. **`kubectl port-forward`** — your laptop's browser can't normally reach
   inside the cluster's private network. This command opens a temporary
   tunnel from `http://127.0.0.1:8080` on your machine straight to the
   frontend pod, so you can actually load the site.

That's the entire loop. Every time you change code, you repeat roughly:
rebuild the image → tell the deployment to use it → check the pods →
reload the page.

---

## 5. A short glossary for anything else you run into

- **Image** — a packaged, runnable snapshot of a program (built once,
  run anywhere).
- **Container** — a running copy of an image.
- **Tag** (like `frontend:v2`) — a label on an image, usually a version.
  `:latest` is a special tag meaning "whatever the newest one is" — it's
  used a lot but is easy to mix up, so this project mostly avoids it in
  favor of explicit tags like `v2`.
- **`imagePullPolicy`** — tells Kubernetes whether to check for a fresher
  copy of an image over the network (`Always`), only pull if it doesn't
  already have a local copy (`IfNotPresent`), or never try to pull at all
  and just use whatever's local (`Never`). Since everything here is built
  locally rather than pushed to a registry, several services are set to
  `Never`/`IfNotPresent` — otherwise Kubernetes would try to fetch the
  image from the internet and fail.
- **Rollout** — the process of a deployment swapping its old pods for new
  ones. `kubectl rollout status deployment/<name> -n boutique` waits for
  that swap to finish successfully.
- **Namespace** (`boutique`) — this whole app's resources are grouped
  under one namespace, separate from Kubernetes' own internal system
  components (which live in a namespace called `kube-system`).

---

## 6. Where to go next

Once these concepts make sense, `LOCAL_DEPLOYMENT.md` in this same folder
has the condensed command-by-command version, plus a troubleshooting
section for network/proxy-specific build errors you may hit on a corporate
machine.
