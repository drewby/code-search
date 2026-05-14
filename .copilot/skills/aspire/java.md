# Java / Spring Boot Integration

> **Source:** <https://aspire.dev/integrations/frameworks/java/>

> Community Toolkit integration. **C# AppHost only** — TypeScript AppHost support is not yet available.

## Install

```shell
aspire add java --source CommunityToolkit
```

Package: [CommunityToolkit.Aspire.Hosting.Java](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.Java)

> **Prerequisite:** Download the [OpenTelemetry Java agent JAR](https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases) and place it in the `./agents` directory relative to your AppHost project.

## AddSpringApp

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var javaApp = builder.AddSpringApp(
    name: "spring-api",
    workingDirectory: "../spring-app",
    otelAgentPath: "../agents/opentelemetry-javaagent.jar")
    .WithHttpEndpoint(port: 8080);

builder.AddProject<Projects.ExampleProject>("apiservice")
    .WithReference(javaApp);

builder.Build().Run();
```

Parameters:
- `name` — resource name in the Aspire dashboard
- `workingDirectory` — path to the directory containing the Spring Boot app
- `otelAgentPath` — path to the OpenTelemetry Java agent JAR file

## Executable hosting

For local development, run Java apps as executables using `JavaAppExecutableResourceOptions`:

```csharp
var javaApp = builder.AddSpringApp(
    name: "spring-api",
    new JavaAppExecutableResourceOptions
    {
        ApplicationName = "spring-app",
        OtelAgentPath = "../agents/opentelemetry-javaagent.jar",
        WorkingDirectory = "../spring-app"
    })
    .WithHttpEndpoint(port: 8080);
```

## Container hosting

For production, host Java apps in containers using `JavaAppContainerResourceOptions`:

```csharp
var javaApp = builder.AddSpringApp(
    name: "spring-api",
    new JavaAppContainerResourceOptions
    {
        OtelAgentPath = "../agents/opentelemetry-javaagent.jar",
        ContainerImageName = "my-spring-app:latest",
        ContainerRegistry = "myregistry.azurecr.io"
    })
    .WithHttpEndpoint(port: 8080);
```

## Configure endpoints

Spring Boot apps use `server.port` to configure the port. Use `WithHttpEndpoint` to expose:

```csharp
var javaApp = builder.AddSpringApp(
    "spring-api",
    "../spring-app",
    "../agents/opentelemetry-javaagent.jar")
    .WithHttpEndpoint(port: 8080);
```

## Certificate trust (Linux/macOS)

Add to `application.properties`:

```properties
server.ssl.trust-store=/path/to/aspire/dev/certificate.p12
server.ssl.trust-store-password=p@ssw0rd1
```

## Observability

The integration uses the OpenTelemetry Java agent to automatically instrument the application and export telemetry to the Aspire dashboard. The agent path is required when calling `AddSpringApp`.

## See also

- [CommunityToolkit.Aspire.Hosting.Java NuGet](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.Java)
- [Aspire Community Toolkit](https://github.com/CommunityToolkit/Aspire)
- [Spring Boot documentation](https://spring.io/projects/spring-boot)
- [OpenTelemetry Java](https://opentelemetry.io/docs/languages/java/)
- [Aspire integrations overview](https://aspire.dev/integrations/overview/)
