# JavaScript/TypeScript Integration

> **Source:** <https://aspire.dev/integrations/frameworks/javascript/>

In Aspire 13, `Aspire.Hosting.NodeJs` was renamed to **`Aspire.Hosting.JavaScript`**. Use the new package name for Aspire 13+ applications.

## Install

```shell
aspire add javascript
```

Package: [Aspire.Hosting.JavaScript](https://www.nuget.org/packages/Aspire.Hosting.JavaScript)

## Resource types

| Type | Method (C#) | Method (TS) | Use case |
|---|---|---|---|
| `JavaScriptAppResource` | `AddJavaScriptApp` | `addJavaScriptApp` | General JS apps |
| `NodeAppResource` | `AddNodeApp` | `addNodeApp` | Run a specific JS file with Node.js |
| `ViteAppResource` | `AddViteApp` | `addViteApp` | Vite apps (auto-registers http endpoint) |
| `NextJsAppResource` | `AddNextJsApp` | `addNextJsApp` | Next.js apps (**experimental** `ASPIREJAVASCRIPT001`) |

## AddJavaScriptApp

### C# AppHost

```csharp
var builder = DistributedApplication.CreateBuilder(args);

var api = builder
    .AddNodeApp("api", "./api", "server.js")
    .WithHttpEndpoint(port: 3001, env: "PORT");

var frontend = builder.AddJavaScriptApp("frontend", "./frontend")
    .WithHttpEndpoint(port: 3000, env: "PORT")
    .WithReference(api);
```

### TypeScript AppHost

```typescript
const builder = await createBuilder();

const api = await builder
    .addNodeApp("api", "./api", "server.js")
    .withHttpEndpoint({ port: 3001, env: "PORT" });

const frontend = await builder.addJavaScriptApp("frontend", "./frontend")
    .withHttpEndpoint({ port: 3000, env: "PORT" })
    .withReference(api);
```

Defaults: npm package manager, `"dev"` script for run, `"build"` script for publish.

Parameters: `name`, `appDirectory`, `runScriptName` (optional, defaults to `"dev"`).

## AddNodeApp

Run a specific JavaScript file with Node.js:

```csharp
var api = builder
    .AddNodeApp("api", "./api", "server.js")
    .WithHttpEndpoint(port: 3000, env: "PORT");
```

Parameters: `name`, `appDirectory`, `scriptPath`.

## AddViteApp

```csharp
var viteApp = builder.AddViteApp("vite-app", "./vite-app")
    .WithReference(api);
```

`AddViteApp` automatically:
- Registers an `http` endpoint and sets the `PORT` env var
- Runs `"dev"` script during development, `"build"` during publish

> **Do NOT call `.WithHttpEndpoint()` on a Vite resource** — it already registers one. Adding another causes a duplicate endpoint error.

> The Vite dev server is development-only. During publish, another resource must serve the built files in production.

## AddNextJsApp

> **Experimental** — suppress `ASPIREJAVASCRIPT001` in C# AppHosts.

```csharp
#pragma warning disable ASPIREJAVASCRIPT001

var nextApp = builder.AddNextJsApp("next-app", "./next-app")
    .WithReference(api);
```

```typescript
const nextApp = await builder
    .addNextJsApp("nextjs", "./nextjs", { runScriptName: "dev" })
    .withEnvironment("API_URL", apiEndpoint)
    .withExternalHttpEndpoints();
```

**Requires** `output: "standalone"` in `next.config.js`:

```js
/** @type {import('next').NextConfig} */
const nextConfig = { output: 'standalone' };
module.exports = nextConfig;
```

To skip config validation: `.DisableBuildValidation()` / `.disableBuildValidation()`.

## Package managers

| Manager | Method | Lockfile behavior (publish) |
|---|---|---|
| npm (default) | — | `npm ci` if `package-lock.json` exists |
| Yarn | `WithYarn()` / `withYarn()` | `yarn install --immutable` (v2+) or `--frozen-lockfile` (v1) |
| pnpm | `WithPnpm()` / `withPnpm()` | `pnpm install --frozen-lockfile` if `pnpm-lock.yaml` exists |
| Bun | `WithBun()` / `withBun()` | `bun install --frozen-lockfile` if `bun.lock`/`bun.lockb` exists |

All package managers auto-install dependencies by default.

```csharp
var app = builder.AddViteApp("app", "./app")
    .WithPnpm();
```

## Custom scripts

```csharp
var app = builder.AddJavaScriptApp("app", "./app")
    .WithRunScript("start")      // dev-time script
    .WithBuildScript("prod");    // publish-time script
```

### Pass arguments

```csharp
var app = builder.AddJavaScriptApp("app", "./app")
    .WithRunScript("dev")
    .WithArgs("--port", "3000", "--host");
```

## Configure endpoints

For `AddJavaScriptApp` and `AddNodeApp` (not `AddViteApp`):

```csharp
var app = builder.AddJavaScriptApp("app", "./app")
    .WithHttpEndpoint(port: 3000, env: "PORT");
```

## Vite configuration

### Custom config file

```csharp
var viteApp = builder.AddViteApp("vite-app", "./vite-app")
    .WithViteConfig("./vite.production.config.js");
```

### HTTPS

```csharp
#pragma warning disable ASPIRECERTIFICATES001

var viteApp = builder.AddViteApp("vite-app", "./vite-app")
    .WithHttpsEndpoint(env: "PORT")
    .WithHttpsDeveloperCertificate();
```

## Pass API URLs to Vite apps

Vite only exposes variables prefixed with `VITE_` to client-side code:

```csharp
var viteApp = builder.AddViteApp("vite-app", "./vite-app")
    .WithReference(api)
    .WithEnvironment("VITE_API_BASE_URL", api.GetEndpoint("http"));
```

```typescript
// src/api.ts
const apiBaseUrl = import.meta.env.VITE_API_BASE_URL;
```

> `import.meta.env` variables are replaced at **build time**. For dynamic runtime values, use a server-rendered config endpoint pattern instead.

## Runtime config for SPA frontends

Since Vite bakes `VITE_*` variables at build time, Aspire runtime env vars won't change a previously built bundle. Use a **config endpoint** pattern:

1. Pass the parameter to the API via `WithEnvironment`
2. Expose a config endpoint in the API (e.g., `GET /api/config`)
3. Fetch the config at SPA startup instead of `import.meta.env`

> Only expose non-secret/public configuration values this way.

## Monorepo / Turborepo

Each app is a separate Aspire resource pointing to its subdirectory:

```csharp
var frontend = builder.AddViteApp("frontend", "./apps/frontend")
    .WithPnpm()
    .WithReference(api);

var dashboard = builder.AddViteApp("dashboard", "./apps/dashboard")
    .WithPnpm()
    .WithReference(api);
```

For Turborepo, use a custom script that delegates to the Turborepo pipeline:

```json
{ "scripts": { "dev": "turbo run dev --filter=frontend" } }
```

## Framework examples

All examples use the TypeScript AppHost. Assumes an API at `./frameworks/api` and Docker Compose as deployment target.

### Shared setup

```typescript
import { createBuilder } from './.modules/aspire.js';

const builder = await createBuilder();
await builder.addDockerComposeEnvironment('compose');

const api = await builder
    .addNodeApp('api', './frameworks/api', 'server.js')
    .withHttpEndpoint({ port: 3001, env: 'PORT' })
    .withExternalHttpEndpoints();

const apiEndpoint = await api.getEndpoint('http');
```

### Vite / React / Vue / Astro static / Angular

```typescript
await builder
    .addViteApp('<name>', './frameworks/<name>', { runScriptName: 'dev' })
    .publishAsStaticWebsite({ apiPath: '/api', apiTarget: api })
    .withExternalHttpEndpoints();
```

Publish method: `publishAsStaticWebsite`.

### Next.js

```typescript
await builder
    .addNextJsApp('nextjs', './frameworks/nextjs', { runScriptName: 'dev' })
    .withEnvironment('API_URL', apiEndpoint)
    .withExternalHttpEndpoints();
```

Requires `output: "standalone"` in `next.config.js`. Publish generates a multi-stage Dockerfile.

### Nuxt

```typescript
await builder
    .addViteApp('nuxt', './frameworks/nuxt', { runScriptName: 'dev' })
    .publishAsNpmScript({ startScriptName: 'start' })
    .withEnvironment('API_URL', apiEndpoint)
    .withEnvironment('NUXT_API_URL', apiEndpoint)
    .withExternalHttpEndpoints();
```

### SvelteKit

```typescript
await builder
    .addViteApp('sveltekit', './frameworks/sveltekit', { runScriptName: 'dev' })
    .publishAsNodeServer('build/index.js', { outputPath: 'build' })
    .withEnvironment('API_URL', apiEndpoint)
    .withExternalHttpEndpoints();
```

### TanStack Start

```typescript
await builder
    .addViteApp('tanstack-start', './frameworks/tanstack-start', { runScriptName: 'dev' })
    .publishAsNodeServer('.output/server/index.mjs', { outputPath: '.output' })
    .withEnvironment('API_URL', apiEndpoint)
    .withExternalHttpEndpoints();
```

### Astro SSR / Remix / Qwik City

```typescript
await builder
    .addViteApp('<name>', './frameworks/<name>', { runScriptName: 'dev' })
    .publishAsNpmScript({ startScriptName: 'start' })
    .withEnvironment('API_URL', apiEndpoint)
    .withExternalHttpEndpoints();
```

For Remix, pass port argument: `runScriptArguments: '-- --port "$PORT"'`.

### Publish method summary

| Framework | Publish method |
|---|---|
| Vite, React, Vue, Astro static, Angular | `publishAsStaticWebsite` |
| Next.js | Built-in (Dockerfile via `addNextJsApp`) |
| SvelteKit, TanStack Start | `publishAsNodeServer` |
| Nuxt, Astro SSR, Remix, Qwik City | `publishAsNpmScript` |

## Production builds

During publish, Aspire:
1. Installs dependencies with deterministic install commands
2. Runs the build script to create production assets
3. Produces build output that another resource must serve

> `AddJavaScriptApp` and `AddViteApp` are **build-only** — they are NOT the production web server. Another resource must serve the built files in production.

## See also

- [Deploy JavaScript apps](https://aspire.dev/deployment/javascript-apps/)
- [Node.js hosting extensions](https://aspire.dev/integrations/frameworks/nodejs-extensions/)
- [External parameters](https://aspire.dev/fundamentals/external-parameters/)
- [Certificate configuration](https://aspire.dev/app-host/certificate-configuration/)
- [What's new in Aspire 13](https://aspire.dev/whats-new/aspire-13/)
