# .NET Project Resources

> **Source:** <https://aspire.dev/integrations/dotnet/project-resources/>

## Install

```shell
aspire add project
```

No separate NuGet package needed — project resource support is built into the Aspire AppHost SDK.

## AddProject — basic usage

### C# AppHost

Add a `ProjectReference` from the AppHost `.csproj` to the target project. Aspire generates a `Projects.*` type at build time:

```xml
<!-- AppHost.csproj -->
<ItemGroup>
  <ProjectReference Include="..\ApiService\ApiService.csproj" />
</ItemGroup>
```

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var api = builder.AddProject<Projects.ApiService>("api");

builder.Build().Run();
```

### TypeScript AppHost

No `ProjectReference` needed — pass the `.csproj` path directly:

```typescript
const builder = await createBuilder();

const api = await builder.addProject("api", "../ApiService/ApiService.csproj");

await builder.build().run();
```

## Resource dependencies (WithReference)

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var cache = builder.AddRedis("cache");
var postgres = builder.AddPostgres("postgres");
var db = postgres.AddDatabase("appdb");

builder.AddProject<Projects.ApiService>("api")
    .WithReference(cache)
    .WithReference(db)
    .WithExternalHttpEndpoints();

builder.Build().Run();
```

Referenced projects receive connection strings and service discovery information through environment variables.

## Launch profiles and endpoints

Project resources read launch profiles from the target project's `launchSettings.json`. Use `launchProfileName` to select a specific profile:

```csharp
builder.AddProject<Projects.InventoryService>(
    "inventoryservice",
    launchProfileName: "https");
```

Launch profile selection precedence:

1. Explicit `launchProfileName` argument
2. AppHost default from `AppHost:DefaultLaunchProfileName` or `DOTNET_LAUNCH_PROFILE`
3. First profile in `launchSettings.json`
4. No launch profile

To skip launch profiles entirely:

```csharp
builder.AddProject<Projects.InventoryService>(
    "inventoryservice",
    launchProfileName: null);
```

## Kestrel endpoints

For ASP.NET Core projects with Kestrel endpoint configuration in `appsettings.Development.json`:

```json
{
  "Kestrel": {
    "Endpoints": {
      "Https": {
        "Url": "https://*:5271"
      }
    }
  }
}
```

Use `ExcludeLaunchProfile` and `ExcludeKestrelEndpoints` via the `configure` callback:

```csharp
builder.AddProject<Projects.InventoryService>(
    name: "inventoryservice",
    configure: static project =>
    {
        project.ExcludeLaunchProfile = true;
        project.ExcludeKestrelEndpoints = false;
    })
    .WithHttpsEndpoint();
```

> If both `applicationUrl` and Kestrel endpoint configuration are active, the AppHost throws an exception.

## Explicit endpoints

```csharp
builder.AddProject<Projects.Networking_Frontend>("frontend")
    .WithHttpEndpoint(port: 5066)
    .WithHttpsEndpoint(port: 7239);
```

## Replicas and proxies

```csharp
builder.AddProject<Projects.Networking_Frontend>("frontend")
    .WithHttpEndpoint(port: 5066)
    .WithReplicas(2);
```

The host port is assigned to the **proxy**, not the underlying service. Each replica listens on its own random internal port. Consumers use the stable proxy endpoint.

## Environment variables

```csharp
builder.AddProject<Projects.ApiService>("api")
    .WithEnvironment("MY_VAR", "value");
```

## Filter endpoints in environment variables

```csharp
builder.AddProject<Projects.Networking_ApiService>("apiservice")
    .WithHttpsEndpoint()
    .WithHttpsEndpoint(port: 19227, name: "admin")
    .WithEndpointsInEnvironment(
        filter: static endpoint => endpoint.Name is not "admin");
```

## AddProject vs AddCSharpApp

| Scenario | Use |
|---|---|
| Standard `.csproj` with `ProjectReference` from AppHost | `AddProject<T>` (C#) / `addProject` (TS) |
| Single `.cs` file or project without `ProjectReference` | `AddCSharpApp` (C#) / `addCSharpApp` (TS) |

In a TypeScript AppHost, `addProject` always takes a path, so the distinction doesn't apply the same way.

## Exclude a project from orchestration

In a C# AppHost, set `IsAspireProjectResource="false"` on the `ProjectReference`:

```xml
<ProjectReference Include="..\MyProject\MyProject.csproj"
                  IsAspireProjectResource="false" />
```

In a TypeScript AppHost, simply omit the `addProject` call.

## Customize generated type names

When multiple projects would generate the same `Projects.*` type, set `AspireProjectMetadataTypeName`:

```xml
<ItemGroup>
  <ProjectReference Include="..\Microservice1\Presentation.Api\Presentation.Api.csproj"
                    AspireProjectMetadataTypeName="MicroService1" />
  <ProjectReference Include="..\Microservice2\Presentation.Api\Presentation.Api.csproj"
                    AspireProjectMetadataTypeName="MicroService2" />
</ItemGroup>
```

## See also

- [C# file-based apps](https://aspire.dev/integrations/dotnet/csharp-file-based-apps/)
- [Launch profiles](https://aspire.dev/integrations/dotnet/launch-profiles/)
- [Inner-loop networking](https://aspire.dev/fundamentals/networking-overview/)
- [Aspire SDK](https://aspire.dev/get-started/aspire-sdk/)
- [TypeScript AppHost](https://aspire.dev/app-host/typescript-apphost/)
