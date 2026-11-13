# .NET (C#, ASP.NET Core Web API / MVC / Blazor)
tags: .net, dotnet, asp.net, aspnet, c#, csharp, blazor, entity framework, ef core, maui, wpf
detect: *.csproj,*.sln
tools: dotnet
scaffold: dotnet new webapi -n {name} -o {name} && dotnet new xunit -n {name}.Tests -o {name}.Tests && dotnet new sln -n {name} && dotnet sln add {name} {name}.Tests
verify: dotnet build --nologo && dotnet test --nologo

## Structure
- Solution with projects: Api (controllers or minimal API endpoints), Application (services, DTOs, validation), Domain (entities, rules), Infrastructure (EF Core DbContext, migrations, external clients), Tests (xUnit).
- EF Core with PostgreSQL (Npgsql) or SQL Server; migrations via `dotnet ef migrations add X`; async everywhere (await, CancellationToken).
- Config in appsettings.json + environment variables/user-secrets (never secrets in appsettings committed).

## Conventions
- DTOs ≠ entities; validation with FluentValidation or data annotations → ProblemDetails 400.
- Auth: ASP.NET Core Identity or JWT bearer; [Authorize(Roles/Policy)] on every non-public endpoint.
- Logging with ILogger/Serilog; global exception handler → ProblemDetails; health checks endpoint.
- Nullable reference types enabled; records for DTOs; dependency injection for services.

## Testing & verify
- xUnit + FluentAssertions; WebApplicationFactory for API tests; Testcontainers for real DB when Docker exists.
- `dotnet build` with zero errors; treat new warnings as work to fix.

## Gotchas
- N+1 queries → Include()/projection with Select; AsNoTracking for reads.
- DbContext is not thread-safe — one per request (scoped).
- Time zones: store UTC (DateTimeOffset), show Asia/Dhaka in UI.
