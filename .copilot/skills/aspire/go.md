# Go Integration

> **Source:** <https://aspire.dev/integrations/frameworks/go-apps/>

> Community Toolkit integration. **C# AppHost only** — TypeScript AppHost support is not yet available.

## Install

```shell
aspire add communitytoolkit-golang
```

Package: [CommunityToolkit.Aspire.Hosting.Golang](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.Golang)

## AddGolangApp

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var goApp = builder.AddGolangApp("go-api", "../go-api")
    .WithHttpEndpoint(env: "PORT")
    .WithHttpHealthCheck("/health");

builder.AddProject<Projects.ExampleProject>("apiservice")
    .WithReference(goApp);

builder.Build().Run();
```

Parameters:
- `name` — resource name in the Aspire dashboard
- `workingDirectory` — path to the directory containing your Go app (runs `go run <executable>` here)
- `executable` (optional) — defaults to `.` (the Go module root)

### Specify the executable target

```csharp
var goApp = builder.AddGolangApp(
    name: "go-api",
    workingDirectory: "../go-api",
    executable: "./cmd/server")
    .WithHttpEndpoint(env: "PORT");
```

## Configure endpoints

```csharp
var goApp = builder.AddGolangApp("go-api", "../go-api")
    .WithHttpEndpoint(port: 8080, env: "PORT");
```

The Go app reads the `PORT` environment variable:

```go
package main

import (
    "fmt"
    "net/http"
    "os"
)

func main() {
    port := os.Getenv("PORT")
    if port == "" {
        port = "8080"
    }

    http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
        fmt.Fprintf(w, "Hello from Go!")
    })

    fmt.Printf("Server listening on port %s\n", port)
    http.ListenAndServe(":"+port, nil)
}
```

## Manage module dependencies

### WithGoModTidy

Runs `go mod tidy` before app start (cleans dependency graph):

```csharp
var goApp = builder.AddGolangApp("go-api", "../go-api")
    .WithGoModTidy()
    .WithHttpEndpoint(env: "PORT");
```

### WithGoModDownload

Runs `go mod download` (downloads deps to local cache without modifying `go.mod`/`go.sum`):

```csharp
var goApp = builder.AddGolangApp("go-api", "../go-api")
    .WithGoModDownload()
    .WithHttpEndpoint(env: "PORT");
```

Both methods run only in **run mode** and have no effect during publish.

## Build tags

Pass `buildTags` for conditional compilation (passed as `-tags` flag to `go run` and `go build`):

```csharp
var goApp = builder.AddGolangApp(
    name: "go-api",
    workingDirectory: "../go-api",
    executable: ".",
    buildTags: ["integration"])
    .WithHttpEndpoint(env: "PORT");
```

## See also

- [CommunityToolkit.Aspire.Hosting.Golang NuGet](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.Golang)
- [Go documentation](https://go.dev/doc/)
- [Aspire Community Toolkit](https://github.com/CommunityToolkit/Aspire)
- [Aspire integrations overview](https://aspire.dev/integrations/overview/)
