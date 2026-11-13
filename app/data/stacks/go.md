# Go backend / CLI
tags: golang, go lang, go language, go backend, go api, go service, go microservice, go server, go diye, gin, fiber, grpc
detect: go.mod
tools: go
scaffold: mkdir -p {name} && cd {name} && go mod init {name}
verify: go vet ./... && go test ./... && go build ./...

## Structure
- cmd/<app>/main.go (wiring only), internal/<domain>/ (handlers, service, repository), internal/platform/ (db, config, logging), migrations/ (goose or golang-migrate), api/ (OpenAPI/proto).
- HTTP: net/http + chi (or gin/echo if chosen); DB: pgx + sqlc (type-safe SQL) or GORM if the project uses it.

## Conventions
- Errors returned and wrapped (fmt.Errorf("doing x: %w", err)); never panic for normal errors; context.Context first arg for I/O.
- Config from env (envconfig), validated at start; structured logs with slog.
- Graceful shutdown (signal.NotifyContext + server.Shutdown); timeouts on http.Server and outgoing clients.
- Interfaces small and defined where used; table-driven tests.

## Testing & verify
- `go test ./...` with httptest for handlers; `go vet` clean; race detector (`go test -race`) for concurrent code.

## Gotchas
- Loop variable capture in goroutines (fixed in Go 1.22+, still watch older go.mod versions).
- Forgetting rows.Close()/resp.Body.Close() → leaks.
- Nil map writes panic — make() first.
