---
name: aspire
description: "Orchestrates Aspire distributed applications using the Aspire CLI for running, debugging, and managing distributed apps. USE FOR: aspire start, aspire stop, start aspire app, aspire describe, list aspire integrations, debug aspire issues, view aspire logs, add aspire resource, aspire dashboard, update aspire apphost. DO NOT USE FOR: non-Aspire .NET apps (use dotnet CLI), container-only deployments (use docker/podman), Azure deployment after local testing (use azure-deploy skill). INVOKES: Aspire CLI commands (aspire start, aspire describe, aspire otel logs, aspire docs search, aspire add), bash. FOR SINGLE OPERATIONS: Use Aspire CLI commands directly for quick resource status or doc lookups."
---

# Aspire Skill

This repository uses Aspire to orchestrate its distributed application. Resources are defined in the AppHost project (`apphost.cs` or `apphost.ts`).

## CLI command reference

| Task | Command |
|---|---|
| Start the app | `aspire start` |
| Start isolated (worktrees) | `aspire start --isolated` |
| Restart the app | `aspire start` (stops previous automatically) |
| Wait for resource healthy | `aspire wait <resource>` |
| Stop the app | `aspire stop` |
| List resources | `aspire describe` or `aspire resources` |
| Run resource command | `aspire resource <resource> <command>` |
| Start/stop/restart resource | `aspire resource <resource> start|stop|restart` |
| View console logs | `aspire logs [resource]` |
| View structured logs | `aspire otel logs [resource]` |
| View traces | `aspire otel traces [resource]` |
| Logs for a trace | `aspire otel logs --trace-id <id>` |
| Add an integration | `aspire add` |
| List running AppHosts | `aspire ps` |
| Update AppHost packages | `aspire update` |
| Search docs | `aspire docs search <query>` |
| Get doc page | `aspire docs get <slug>` |
| List doc pages | `aspire docs list` |
| Environment diagnostics | `aspire doctor` |
| List resource MCP tools | `aspire mcp tools` |
| Call resource MCP tool | `aspire mcp call <resource> <tool> --input <json>` |

Most commands support `--format Json` for machine-readable output. Use `--apphost <path>` to target a specific AppHost.

## Key workflows

### Running in agent environments

Use `aspire start` to run the AppHost in the background. When working in a git worktree, use `--isolated` to avoid port conflicts and to prevent sharing user secrets or other local state with other running instances:

```bash
aspire start --isolated
```

Use `aspire wait <resource>` to block until a resource is healthy before interacting with it:

```bash
aspire start --isolated
aspire wait myapi
```

Relaunching is safe — `aspire start` automatically stops any previous instance. Re-run `aspire start` whenever changes are made to the AppHost project.

### Debugging issues

Before making code changes, inspect the app state:

1. `aspire describe` — check resource status
2. `aspire otel logs <resource>` — view structured logs
3. `aspire logs <resource>` — view console output
4. `aspire otel traces <resource>` — view distributed traces

### Adding integrations

Use `aspire docs search` to find integration documentation, then `aspire docs get` to read the full guide. Use `aspire add` to add the integration package to the AppHost.

After adding an integration, restart the app with `aspire start` for the new resource to take effect.

### Using resource MCP tools

Some resources expose MCP tools (e.g. `WithPostgresMcp()` adds SQL query tools). Discover and call them via CLI:

```bash
aspire mcp tools                                              # list available tools
aspire mcp tools --format Json                                # includes input schemas
aspire mcp call <resource> <tool> --input '{"key":"value"}'   # invoke a tool
```

## Important rules

- **NEVER run `aspire start` from an agent context.** Running `aspire start` stops the current instance and starts a new session, which **wipes all logs, traces, and spans** from the previous session. If the Aspire MCP tools are unavailable, restart the MCP service instead. If you cannot restart the MCP service, ask the user to do it. Only the user should start/restart Aspire.
- **To restart, just run `aspire start` again** — it automatically stops the previous instance. NEVER use `aspire stop` then `aspire run`. NEVER use `aspire run` at all.
- Use `--isolated` when working in a worktree.
- **Avoid persistent containers** early in development to prevent state management issues.
- **Never install the Aspire workload** — it is obsolete.
- Prefer `aspire.dev` and `learn.microsoft.com/dotnet/aspire` for official documentation.

## Playwright CLI

If configured, use Playwright CLI for functional testing of resources. Get endpoints via `aspire describe`. Run `playwright-cli --help` for available commands.

## How an Aspire project is organized

### The standard three-project pattern

Most Aspire solutions follow a three-project structure:

| Project | Role |
|---------|------|
| **AppHost** | The orchestrator — defines and wires up all resources (the composition root) |
| **ServiceDefaults** | Shared cross-cutting concerns (OpenTelemetry, health checks, resilience, service discovery) |
| **Application(s)** | Your actual backend/frontend services |

An `aspire.config.json` at the repo root points the Aspire CLI to the AppHost project.

### What's in the AppHost

The AppHost file (`AppHost.cs` or `apphost.ts`) is the composition root for the distributed app. It:

1. **Registers resources** — .NET projects, containers, executables, JavaScript apps, Python apps, etc.
2. **Wires dependencies** — `WithReference(other)` connects resources via service discovery.
3. **Declares health checks** — `WithHttpHealthCheck("/health")` tells Aspire when a resource is ready.
4. **Injects environment variables** — `WithEnvironment("KEY", value)` passes config to processes.
5. **Controls startup order** — `WaitFor(dependency)` ensures services start in the right sequence.

The AppHost itself contains no business logic — it's purely declarative orchestration.

### How ServiceDefaults works (.NET)

For .NET services, the ServiceDefaults project is a shared library that provides:

- **OpenTelemetry** — logging, metrics, and tracing wired to the Aspire dashboard
- **Health checks** — `/health` (readiness) and `/alive` (liveness) endpoints
- **Service discovery** — resources find each other by name, not hardcoded URLs
- **HTTP resilience** — automatic retry and circuit-breaker on outbound HTTP calls

The server calls `builder.AddServiceDefaults()` as its first setup step. Non-.NET services configure these concerns manually (see framework-specific docs below).

### How it all connects at runtime

```
aspire start
    │
    ├── Launches AppHost process
    │       │
    │       ├── Starts backend services (ports auto-assigned)
    │       │       └── OTel, health checks, service discovery
    │       │
    │       ├── Starts frontend apps (configured ports)
    │       │       └── WithReference(backend) → service discovery
    │       │       └── WaitFor(backend) → waits until healthy
    │       │
    │       └── Aspire Dashboard (auto) → collects OTel traces/logs/metrics
    │
    └── aspire.config.json points CLI to the AppHost
```

## Framework integration reference

Aspire supports multiple runtimes and languages. Each has a dedicated reference doc:

| Runtime | Package | AppHost Support | Reference |
|---------|---------|-----------------|-----------|
| **.NET Projects** | Built-in | C# + TS | [dotnet-projects.md](dotnet-projects.md) |
| **C# File-Based** | Built-in (experimental) | C# + TS | [dotnet-file-based.md](dotnet-file-based.md) |
| **Python** | `Aspire.Hosting.Python` | C# + TS | [python.md](python.md) |
| **JavaScript/TS** | `Aspire.Hosting.JavaScript` | C# + TS | [javascript.md](javascript.md) |
| **Go** | `CommunityToolkit.Aspire.Hosting.Golang` | C# only | [go.md](go.md) |
| **Java** | `CommunityToolkit.Aspire.Hosting.Java` | C# only | [java.md](java.md) |
| **PowerShell** | `CommunityToolkit.Aspire.Hosting.PowerShell` | C# only | [powershell.md](powershell.md) |
| **Rust** | `CommunityToolkit.Aspire.Hosting.Rust` | C# only | [rust.md](rust.md) |

### Quick comparison: .NET vs. non-.NET resources

| Concern | .NET (first-class) | Python / JS / Go / Java / Rust |
|---------|-------------------|-------------------------------|
| **AppHost registration** | `AddProject<T>()` with compile-time types | `AddPythonApp()`, `AddViteApp()`, `AddGolangApp()`, etc. |
| **ServiceDefaults** | Shared C# library — OTel, health, resilience auto-wired | Configure OTel, health endpoints manually in the target runtime |
| **Service discovery** | Automatic via `AddServiceDiscovery()` — URL resolved by name | Aspire injects env vars (`services__name__http__0` or `ConnectionStrings__name`) — read manually |
| **OpenTelemetry** | Auto-wired via ServiceDefaults → Aspire dashboard | Configure OTLP exporter pointing at Aspire's collector endpoint |
| **Health checks** | Built-in ASP.NET Core health middleware | Write a `/health` endpoint manually; Aspire polls it the same way |
| **Build/launch** | Aspire builds and runs the .csproj directly | Container, executable, or runtime-specific launcher (cargo run, go run, uvicorn, npm run dev) |

### Adding a new framework resource

```bash
aspire add                          # interactive — search for the integration
aspire add python                   # direct — install Aspire.Hosting.Python
aspire add communitytoolkit-rust    # community — install CommunityToolkit package
```

After adding, register the resource in the AppHost and restart with `aspire start`.