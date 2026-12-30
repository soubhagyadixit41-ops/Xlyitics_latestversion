# Authentication Flow

```mermaid
sequenceDiagram
    participant U as Browser
    participant API as FastAPI
    participant DB as PostgreSQL

    U->>API: POST /api/auth/register
    API->>DB: Store Argon2 password hash
    U->>API: POST /api/auth/login
    API->>DB: Verify user and create refresh token
    API-->>U: Access token + secure refresh cookie
    U->>API: Authenticated request
    API->>API: Validate JWT and resolve current user
    API->>DB: Enforce owner-scoped resource query
    U->>API: POST /api/auth/refresh
    API->>DB: Rotate and revoke refresh token
```

Private datasets, jobs, results, analytics, and chat history are resolved through the authenticated user and ownership checks. Refresh tokens are persisted and rotated rather than treated as stateless bearer values.
