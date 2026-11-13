# Java (Spring Boot)
tags: java, spring, spring boot, springboot, maven, gradle, jpa, hibernate
detect: pom.xml,build.gradle
tools: java
scaffold: curl -s https://start.spring.io/starter.zip -d type=maven-project -d language=java -d dependencies=web,data-jpa,validation,postgresql,security,actuator -d name={name} -d artifactId={name} -o {name}.zip && unzip {name}.zip -d {name}
verify: (test -x ./mvnw && ./mvnw -q -B verify) || (test -x ./gradlew && ./gradlew test build) || mvn -q -B verify

## Structure
- com.<org>.<app>: controller/ (REST, DTOs), service/ (business logic, @Transactional), repository/ (Spring Data JPA), domain/ (entities), config/ (security, CORS), exception/ (@ControllerAdvice → ProblemDetail).
- Flyway or Liquibase migrations in src/main/resources/db/migration; application.yml with profiles (dev/prod), secrets from env.

## Conventions
- Constructor injection (final fields), no field @Autowired. DTOs (records) ≠ entities; @Valid on request bodies.
- Spring Security: stateless JWT or session; method security for roles; CSRF on for cookie sessions.
- Pagination (Pageable) on lists; avoid exposing entities directly (lazy-loading surprises).

## Testing & verify
- JUnit 5 + Spring Boot Test (@WebMvcTest, @DataJpaTest), Testcontainers for PostgreSQL/MSSQL when Docker exists.

## Gotchas
- N+1 with lazy relations → fetch joins / entity graphs.
- @Transactional on private methods or self-calls does nothing (proxy).
- Time zones: use Instant/OffsetDateTime, store UTC.
