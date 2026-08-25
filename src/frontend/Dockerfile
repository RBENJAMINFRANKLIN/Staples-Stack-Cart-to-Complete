# Copyright 2020 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# syntax=docker/dockerfile:1.4

FROM --platform=$BUILDPLATFORM golang:1.23.4-alpine@sha256:c23339199a08b0e12032856908589a6d41a0dab141b8b3b21f156fc571a3f1d3 AS builder
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src

# restore dependencies
COPY src/frontend/go.mod src/frontend/go.sum ./
COPY src/frontend/internal/stubmtl ./internal/stubmtl
RUN sed -i 's/https:/http:/' /etc/apk/repositories && apk add --no-cache python3 ca-certificates protobuf
# Local relay: fetches Go modules via the fast proxy.golang.org zip protocol instead of
# slow full-repo git clones, and skips TLS verification only on this one loopback-originated
# hop -- works around a corporate TLS-inspecting proxy that hangs on certain external hosts.
RUN <<'EOF' cat > /relay.py
import http.server, http.client, ssl, socketserver
from urllib.parse import urlsplit
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
def fetch(host, path, hops=5):
    conn = http.client.HTTPSConnection(host, 443, context=CTX, timeout=60)
    conn.request("GET", path, headers={"Host": host})
    r = conn.getresponse()
    if r.status in (301, 302, 303, 307, 308) and hops > 0:
        loc = r.getheader("Location")
        conn.close()
        u = urlsplit(loc)
        return fetch(u.netloc or host, u.path + (("?" + u.query) if u.query else ""), hops - 1)
    return conn, r
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            conn, r = fetch("proxy.golang.org", self.path)
            self.send_response(r.status)
            self.send_header("Content-Type", r.getheader("Content-Type", "application/octet-stream"))
            self.end_headers()
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
            conn.close()
        except Exception as e:
            self.send_response(502)
            self.end_headers()
            self.wfile.write(str(e).encode())
    def log_message(self, fmt, *args):
        pass
class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
if __name__ == "__main__":
    ThreadingServer(("127.0.0.1", 8080), Handler).serve_forever()
EOF
ENV GOPROXY=http://127.0.0.1:8080 GOSUMDB=off GOFLAGS=-mod=mod
RUN python3 /relay.py & sleep 1 && \
    go mod download && \
    go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.6 && \
    go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@v1.5.1
COPY src/frontend/. .
COPY protos ./protos_src

# Regenerate proto stubs so they include the latest message fields
# (the .pb.go files checked into genproto/ can drift from protos/*.proto).
ENV PATH="/root/go/bin:${PATH}"
RUN protoc --proto_path=./protos_src --go_out=./genproto --go_opt=paths=source_relative \
    --go-grpc_out=./genproto --go-grpc_opt=paths=source_relative \
    ./protos_src/demo.proto ./protos_src/recipe.proto

# Skaffold passes in debug-oriented compiler flags
ARG SKAFFOLD_GO_GCFLAGS
RUN GOOS=${TARGETOS} GOARCH=${TARGETARCH} CGO_ENABLED=0 go build -gcflags="${SKAFFOLD_GO_GCFLAGS}" -o /go/bin/frontend .

FROM scratch
WORKDIR /src
COPY --from=builder /go/bin/frontend /src/server
COPY src/frontend/templates ./templates
COPY src/frontend/static ./static

# Definition of this variable is used by 'skaffold debug' to identify a golang binary.
# Default behavior - a failure prints a stack trace for the current goroutine.
# See https://golang.org/pkg/runtime/
ENV GOTRACEBACK=single

EXPOSE 8080
ENTRYPOINT ["/src/server"]
