# C# File-Based Apps

> **Source:** <https://aspire.dev/integrations/dotnet/csharp-file-based-apps/>

> `AddCSharpApp` is **experimental** (`ASPIRECSHARPAPPS001`). Suppress the diagnostic before use.

## Install

No separate package needed — `AddCSharpApp` is built into the Aspire AppHost SDK.

## AddCSharpApp — basic usage

### C# AppHost

```csharp
#pragma warning disable ASPIRECSHARPAPPS001

var builder = DistributedApplication.CreateBuilder(args);

// Point to a single .cs file
builder.AddCSharpApp("worker", "../worker/Program.cs");

// Or point to a .csproj file
builder.AddCSharpApp("api", "../api/Api.csproj");

// Or point to a directory containing a .csproj
builder.AddCSharpApp("frontend", "../frontend/");

builder.Build().Run();
```

### TypeScript AppHost

```typescript
const builder = await createBuilder();

await builder.addCSharpApp("worker", "../worker/Program.cs");

await builder.build().run();
```

TypeScript AppHosts call `addCSharpApp` without any diagnostic suppression.

## Suppress the ASPIRECSHARPAPPS001 diagnostic

**Pragma directive:**

```csharp
#pragma warning disable ASPIRECSHARPAPPS001
builder.AddCSharpApp("worker", "../worker/Program.cs");
#pragma warning restore ASPIRECSHARPAPPS001
```

**Project file:**

```xml
<PropertyGroup>
    <NoWarn>$(NoWarn);ASPIRECSHARPAPPS001</NoWarn>
</PropertyGroup>
```

**EditorConfig:**

```ini
[*.{cs,vb}]
dotnet_diagnostic.ASPIRECSHARPAPPS001.severity = none
```

## Resource dependencies

File-based apps integrate fully with the Aspire resource model:

```csharp
#pragma warning disable ASPIRECSHARPAPPS001

var builder = DistributedApplication.CreateBuilder(args);

var cache = builder.AddRedis("cache");
var db = builder.AddPostgres("pg").AddDatabase("mydb");

builder.AddCSharpApp("worker", "../worker/Program.cs")
    .WithReference(cache)
    .WithReference(db)
    .WithExternalHttpEndpoints();

builder.Build().Run();
```

## Configure options

The `AddCSharpApp` method accepts an optional `Action<ProjectResourceOptions>` callback:

```csharp
#pragma warning disable ASPIRECSHARPAPPS001

builder.AddCSharpApp("api", "../api/Api.cs", options =>
{
    options.LaunchProfileName = "https";
    options.ExcludeLaunchProfile = false;
    options.ExcludeKestrelEndpoints = false;
});
```

| Option | Description |
|---|---|
| `LaunchProfileName` | Launch profile to use from `launchSettings.json` |
| `ExcludeLaunchProfile` | When `true`, ignores launch profile settings |
| `ExcludeKestrelEndpoints` | When `true`, doesn't auto-add Kestrel endpoints |

## File-based AppHost

The AppHost itself can be a file-based C# app using the `#:sdk` directive:

```csharp
#:sdk Aspire.AppHost.Sdk@13.1.0
#:package Aspire.Hosting.Redis@13.1.0

#pragma warning disable ASPIRECSHARPAPPS001

var builder = DistributedApplication.CreateBuilder(args);

var cache = builder.AddRedis("cache");

builder.AddCSharpApp("worker", "../worker/Program.cs")
    .WithReference(cache);

builder.Build().Run();
```

Use `#:package` directives to add NuGet references directly in the source file. The `#:sdk` and `#:package` directives are C#-specific — TypeScript AppHosts are already file-based scripts with no project file required.

## Limitations

- **Experimental** — API may change in future releases
- **Single-file only** — limited to a single `.cs` file per resource
- **.NET 10 SDK required** — file-based app execution requires .NET 10 SDK or later
- **No deployment support** — designed for local development scenarios only

## AddProject vs AddCSharpApp

| Scenario | Use |
|---|---|
| Standard `.csproj` with `ProjectReference` | `AddProject<T>` |
| Single `.cs` file or no `ProjectReference` | `AddCSharpApp` |

When pointing to a `.csproj` or directory, `AddCSharpApp` behaves like `AddProject<T>` but without requiring a `ProjectReference` from the AppHost.

## See also

- [Project resources](https://aspire.dev/integrations/dotnet/project-resources/)
- [Aspire SDK](https://aspire.dev/get-started/aspire-sdk/)
- [ASPIRECSHARPAPPS001 diagnostic](https://aspire.dev/diagnostics/aspirecsharpapps001/)
- [What's new in Aspire 13](https://aspire.dev/whats-new/aspire-13/)
