# Microsoft SQL Server (MSSQL)
tags: mssql, sql server, microsoft sql, t-sql, azure sql, sqlserver
detect: docker-compose.yml:mssql
tools: sqlcmd
scaffold: docker run -d --name {name}-mssql -e ACCEPT_EULA=Y -e MSSQL_SA_PASSWORD='Change-Me-123!' -p 1433:1433 mcr.microsoft.com/mssql/server:2022-latest
verify:

## Schema & data
- Keys: INT/BIGINT IDENTITY or UNIQUEIDENTIFIER with NEWSEQUENTIALID() (never NEWID() as clustered key); DATETIME2/DATETIMEOFFSET (UTC); DECIMAL(12,2) for money; NVARCHAR for Bangla/Unicode text (VARCHAR loses Bangla).
- Migrations via EF Core / Flyway / DbUp; schema per module (dbo, sales, hr) for big systems.

## Performance
- Clustered index on the narrow ever-increasing key; nonclustered indexes covering frequent queries (INCLUDE columns); check actual execution plans; avoid functions on indexed columns in WHERE.
- Parameterised queries (prevents injection + plan cache bloat); watch parameter sniffing on skewed data.
- Connection pooling is automatic in ADO.NET/JDBC — keep connection strings identical; open late, close early.
- Pagination: OFFSET … FETCH for small pages, keyset for deep lists.

## Security
- Separate login per app with least privilege (no sa in apps); Always Encrypted / TDE for sensitive data; TLS (Encrypt=True).
