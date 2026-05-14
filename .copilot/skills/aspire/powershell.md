# PowerShell Integration

> **Source:** <https://aspire.dev/integrations/frameworks/powershell/>

> Community Toolkit integration. **C# AppHost only** — TypeScript AppHost support is not yet available. Requires **PowerShell Core (pwsh) 7.4+** on the system `PATH`.

## Install

```shell
aspire add communitytoolkit-powershell
```

Package: [CommunityToolkit.Aspire.Hosting.PowerShell](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.PowerShell)

## AddPowerShell

Register a PowerShell resource in the AppHost:

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var storage = builder.AddAzureStorage("storage").RunAsEmulator();
var blob = storage.AddBlobs("myblob");

var ps = builder.AddPowerShell("ps")
    .WithReference(blob)
    .WaitFor(storage);

builder.Build().Run();
```

## AddScript

Add inline PowerShell script content to a resource:

```csharp
var ps = builder.AddPowerShell("ps");

var script1 = ps.AddScript("script1", """
    param($name)

    Write-Information "Hello, $name"
    Write-Information "`$myblob is $myblob"

    az storage container create --connection-string $myblob -n demo
    az storage blob upload --connection-string $myblob -c demo --file ./scripts/script.ps1

    Write-Information "Blob uploaded"
""").WithArgs("world");

var script2 = ps.AddScript("script2", """
    & ./scripts/script.ps1 @args
""")
    .WithArgs(2, 3)
    .WaitForCompletion(script1);

builder.Build().Run();
```

Parameters: `name` (script resource name), `script` (PowerShell script content).

## WithReference

Injects connection strings and resource references as variables in the script scope:

```csharp
var storage = builder.AddAzureStorage("storage").RunAsEmulator();
var blob = storage.AddBlobs("myblob");

var ps = builder.AddPowerShell("ps")
    .WithReference(blob);
// The $myblob variable is now available in scripts

ps.AddScript("demo", """
    Write-Information "Connection string: $myblob"
""");
```

## WaitFor / WaitForCompletion

**WaitFor** — PowerShell resource waits for another resource to be ready:

```csharp
var ps = builder.AddPowerShell("ps")
    .WaitFor(storage);
```

**WaitForCompletion** — script waits for another script to finish:

```csharp
var script1 = ps.AddScript("setup", """
    Write-Information "Setting up resources"
""");

var script2 = ps.AddScript("process", """
    Write-Information "Processing after setup"
""").WaitForCompletion(script1);
```

## WithArgs

Pass arguments to scripts. Scripts define parameters using PowerShell's `param()` block:

```csharp
var script = ps.AddScript("process-data", """
    param($count, $name)

    Write-Information "Processing $count items for $name"
""").WithArgs(5, "demo");
```

## Script execution order

Control order with `WaitForCompletion`. Without it, scripts may execute in parallel.

## Working directory

Scripts execute in the AppHost's working directory. Access files with relative paths:

```csharp
ps.AddScript("file-ops", """
    $pwd | Write-Information
    Get-ChildItem ./scripts
""");
```

## Debugging

1. Add `Wait-Debugger` in your script
2. While the script is paused, open a pwsh 7.4+ terminal:

```powershell
Get-PSHostProcessInfo
Enter-PSHostProcess -Id <ProcessId>
Get-Runspace
Debug-Runspace -Id <RunspaceId>
```

## See also

- [CommunityToolkit.Aspire.Hosting.PowerShell NuGet](https://www.nuget.org/packages/CommunityToolkit.Aspire.Hosting.PowerShell)
- [Aspire Community Toolkit](https://github.com/CommunityToolkit/Aspire)
- [PowerShell documentation](https://learn.microsoft.com/powershell/)
- [Enter-PSHostProcess docs](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/enter-pshostprocess)
- [Aspire integrations overview](https://aspire.dev/integrations/overview/)
