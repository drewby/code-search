# Rust Integration

> **Source:** <https://aspire.dev/integrations/frameworks/rust/>

> Community Toolkit integration. **C# AppHost only** — TypeScript AppHost support is not yet available. Requires **`cargo`** on the system `PATH`.

## Install

```shell
aspire add communitytoolkit-rust
```

Package: [CommunityToolkit.Aspire.Hosting.Rust](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.Rust)

## AddRustApp

Registers a Rust application as a resource. Aspire runs `cargo run` in the specified `workingDirectory`:

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var rustApp = builder.AddRustApp("rust-api", workingDirectory: "../rust-app")
    .WithHttpEndpoint(port: 8080, env: "PORT");

builder.AddProject<Projects.ExampleProject>("apiservice")
    .WithReference(rustApp);

builder.Build().Run();
```

Parameters:
- `name` — resource name in the Aspire dashboard
- `workingDirectory` — path to the directory containing the Rust project (where `Cargo.toml` lives)

## Configure endpoints

Use `WithHttpEndpoint` to expose an HTTP endpoint and inject the port as an environment variable:

```csharp
var rustApp = builder.AddRustApp("rust-api", "../rust-app")
    .WithHttpEndpoint(port: 8080, env: "PORT");
```

The Rust app reads `PORT` from the environment:

```rust
use std::env;
use actix_web::{web, App, HttpServer, Responder};

async fn greet() -> impl Responder {
    "Hello from Rust!"
}

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    let port = env::var("PORT").unwrap_or_else(|_| "8080".to_string());
    let addr = format!("0.0.0.0:{}", port);

    println!("Server listening on {}", addr);

    HttpServer::new(|| {
        App::new()
            .route("/", web::get().to(greet))
    })
    .bind(addr)?
    .run()
    .await
}
```

## Custom arguments (WithArgs)

Pass custom arguments to `cargo run`:

```csharp
var rustApp = builder.AddRustApp("rust-api", "../rust-app")
    .WithArgs("--release")
    .WithHttpEndpoint(port: 8080, env: "PORT");
```

Use `WithArgs` for flags like `--release`, feature flags, or other `cargo run` arguments.

## See also

- [CommunityToolkit.Aspire.Hosting.Rust NuGet](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.Rust)
- [Rust documentation](https://www.rust-lang.org/learn)
- [Cargo documentation](https://doc.rust-lang.org/cargo/)
- [Aspire Community Toolkit](https://github.com/CommunityToolkit/Aspire)
- [Aspire integrations overview](https://aspire.dev/integrations/overview/)
