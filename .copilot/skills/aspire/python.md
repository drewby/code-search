# Python Integration

> **Source:** <https://aspire.dev/integrations/frameworks/python/>

As of Aspire 13, Python is a first-class workload with `Aspire.Hosting.Python`. The previous `CommunityToolkit.Aspire.Hosting.Python.Extensions` package is deprecated.

## Install

```shell
aspire add python
```

Package: [Aspire.Hosting.Python](https://www.nuget.org/packages/Aspire.Hosting.Python)

## AddPythonApp

Run a Python script directly.

### C# AppHost

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var python = builder.AddPythonApp(
        name: "python-api",
        projectDirectory: "../python-app",
        scriptPath: "main.py")
    .WithHttpEndpoint(port: 8000, env: "PORT");

builder.AddProject<Projects.ExampleProject>("example")
    .WithReference(python);

builder.Build().Run();
```

### TypeScript AppHost

```typescript
const builder = await createBuilder();

const python = await builder.addPythonApp(
    "python-api", "../python-app", "main.py");
python.withHttpEndpoint({ port: 8000, env: "PORT" });

await builder.build().run();
```

Parameters: `name`, `projectDirectory` / `appDirectory`, `scriptPath`.

## AddPythonModule

Run a Python module (`python -m <module>`):

```csharp
var python = builder.AddPythonModule(
        name: "python-module",
        projectDirectory: "../python-app",
        moduleName: "mymodule")
    .WithHttpEndpoint(port: 8000, env: "PORT");
```

## AddPythonExecutable

Run a CLI tool installed in the virtual environment (e.g., `uvicorn`):

```csharp
var python = builder.AddPythonExecutable(
    name: "python-tool",
    projectDirectory: "../python-app",
    executable: "uvicorn",
    args: ["main:app", "--host", "0.0.0.0", "--port", "8000"]);
```

> In the TypeScript AppHost, `addPythonExecutable` accepts only `name`, `appDirectory`, and `executableName`. Pass additional arguments by chaining `.withArgs(...)`.

## AddUvicornApp

For ASGI frameworks (FastAPI, Starlette, Quart):

```csharp
var python = builder.AddUvicornApp(
        name: "python-api",
        projectDirectory: "../python-app",
        appName: "main:app")
    .WithHttpEndpoint(port: 8000, env: "PORT");
```

Parameters: `name`, `projectDirectory` / `appDirectory`, `appName` / `app` — the ASGI application in `module:variable` format.

### Uvicorn configuration

```csharp
var python = builder.AddUvicornApp("python-api", "../python-app", "main:app")
    .WithHttpEndpoint(port: 8000, env: "PORT")
    .WithEnvironment("UVICORN_WORKERS", "4")
    .WithEnvironment("UVICORN_LOG_LEVEL", "info");
```

Environment variables: `UVICORN_PORT`, `UVICORN_HOST`, `UVICORN_WORKERS`, `UVICORN_LOG_LEVEL`.

## Virtual environment management

Aspire auto-detects and uses a virtual environment in the project directory when `requirements.txt` or `pyproject.toml` is found.

### Custom virtual environment

```csharp
builder.AddPythonApp("python-api", "../python-app", "main.py")
    .WithVirtualEnvironment("../python-app/.venv");
```

### Disable virtual environment

```csharp
builder.AddPythonApp("python-api", "../python-app", "main.py")
    .WithoutVirtualEnvironment();
```

> `WithoutVirtualEnvironment` is not yet available in the TypeScript AppHost.

## Package management

### uv (fast)

```csharp
builder.AddUvicornApp("python-api", "../python-app", "main:app")
    .WithUv()
    .WithHttpEndpoint(port: 8000, env: "PORT");
```

### pip (explicit)

```csharp
builder.AddPythonApp("python-api", "../python-app", "main.py")
    .WithPip()
    .WithHttpEndpoint(port: 8000, env: "PORT");
```

### Auto-detection

If neither `WithUv` nor `WithPip` is specified, Aspire selects automatically:
- `pyproject.toml` → **uv**
- `requirements.txt` → **pip**

## Configure endpoints

```csharp
builder.AddUvicornApp("python-api", "../python-app", "main:app")
    .WithHttpEndpoint(port: 8000, env: "PORT");
```

### Multiple endpoints

```csharp
builder.AddPythonApp("python-api", "../python-app", "main.py")
    .WithHttpEndpoint(port: 8000, env: "HTTP_PORT", name: "http")
    .WithHttpEndpoint(port: 8443, env: "HTTPS_PORT", name: "https");
```

## Health checks

```csharp
builder.AddUvicornApp("python-api", "../python-app", "main:app")
    .WithHttpEndpoint(port: 8000, env: "PORT")
    .WithHttpHealthCheck("/health");
```

## Environment variables

```csharp
builder.AddPythonApp("python-api", "../python-app", "main.py")
    .WithEnvironment("DEBUG", "true")
    .WithEnvironment("LOG_LEVEL", "debug");
```

## Service discovery (WithReference)

```csharp
var db = builder.AddPostgres("postgres").AddDatabase("mydb");

var python = builder.AddPythonApp("python-api", "../python-app", "main.py")
    .WithReference(db);
```

Read the connection string in Python:

```python
import os
connection_string = os.environ.get("ConnectionStrings__mydb")
```

Note the double-underscore separator (`ConnectionStrings__resourcename`).

## HTTPS configuration

```csharp
builder.AddUvicornApp("python-api", "../python-app", "main:app")
    .WithHttpsEndpoint(port: 8443, env: "PORT")
    .WithHttpsDeveloperCertificate();
```

`WithHttpsDeveloperCertificate` exports the ASP.NET Core dev certificate and injects `ASPNETCORE_Kestrel__Certificates__Default__KeyPath` / `__Path` environment variables. Read them in Uvicorn startup:

```python
import os, uvicorn

ssl_keyfile = os.environ.get("ASPNETCORE_Kestrel__Certificates__Default__KeyPath")
ssl_certfile = os.environ.get("ASPNETCORE_Kestrel__Certificates__Default__Path")

uvicorn.run("main:app", host="0.0.0.0",
            port=int(os.environ.get("PORT", 8443)),
            ssl_keyfile=ssl_keyfile, ssl_certfile=ssl_certfile)
```

## Internal vs external endpoints

By default, services are internal only. Use `WithExternalHttpEndpoints` to expose publicly:

```csharp
var publicApi = builder.AddUvicornApp("public-api", "../public-api", "main:app")
    .WithHttpEndpoint(port: 8000, env: "PORT")
    .WithExternalHttpEndpoints();
```

## Debugging

The Aspire VS Code extension auto-attaches the debugger to Python applications. Set breakpoints and run the AppHost — zero-configuration debugging.

## Deployment

Aspire auto-generates a production-ready Dockerfile tailored to the detected Python version and dependency configuration.

## See also

- [Aspire.Hosting.Python NuGet](https://www.nuget.org/packages/Aspire.Hosting.Python)
- [Uvicorn docs](https://www.uvicorn.org/)
- [uv package manager](https://docs.astral.sh/uv/)
- [FastAPI docs](https://fastapi.tiangolo.com/)
- [Aspire integrations overview](https://aspire.dev/integrations/overview/)
