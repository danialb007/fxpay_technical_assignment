# FXPay – Wallet and Transaction API

## Project Structure

The project is separated into a few Django applications, each with a specific responsibility.

- `authentication/`: Custom user model, user endpoints, and JWT authentication.
- `finance/`: Wallets, transactions, ledger entries, financial operations, and background tasks.
- `api/`: API routing and application-level URL configuration.
- `core/`: Django settings, application configuration, and Celery initialization.

The idea behind this structure is to keep authentication, financial logic, and project configuration separate without introducing unnecessary architectural complexity for the scope of the assignment.

## Main Implementation Decisions

### 1. Atomic Operations and Database Locking

One of the main concerns in a wallet system is concurrent requests.

Imagine a user has $100 and sends two withdrawal or transfer requests at almost the same time. Without proper synchronization, both requests could read the same initial balance and spend more money than the user actually has.

To reduce this risk, I used:

- `transaction.atomic()` to group related database operations.
- `select_for_update()` to lock wallet rows during critical operations.
- A consistent ordering when locking two wallets during transfers.

The consistent locking order is particularly useful for reducing the possibility of deadlocks when two users transfer money to each other simultaneously.

The goal is to ensure that balance updates, transaction creation, and ledger entries either succeed together or roll back together.

### 2. Idempotency Protection

Financial APIs should not process the same request multiple times simply because a client retries it.

For this reason, I added idempotency support to transfers and deposits.

For transfers, the API accepts an `Idempotency-Key` header. An optional `external_id` can also be used as the key.

A request fingerprint is generated from the relevant request data. This allows the application to distinguish between a legitimate retry and an attempt to reuse an existing key with different transaction details.

The application also checks for existing transactions and uses a database uniqueness constraint to provide an additional layer of protection.

For deposits, the external transaction ID is used to identify duplicate webhook requests.

This is especially important when working with payment gateways, where webhook delivery can happen more than once.

### 3. Withdrawal Processing with Celery

Withdrawals are handled differently from internal transfers.

When a withdrawal is requested, the application first moves the requested amount from the available balance to the locked balance.

A pending transaction is created, and a Celery task is dispatched to handle the next processing step.

This approach allows the API to respond without keeping the HTTP request open while waiting for an external payment provider.

The task currently uses a simulated payment gateway with a random success or failure result. In a real integration, this would be replaced by an actual provider API.

The intention is to keep potentially slow external payment operations separate from the request-response cycle.

### 4. Payment Webhook Verification

The deposit endpoint accepts requests from an external payment gateway.

Since these requests do not come from authenticated application users, JWT authentication is not used for this endpoint.

Instead, the request signature is verified using HMAC-SHA256.

I also used constant-time signature comparison with `hmac.compare_digest()` to avoid timing-based comparison issues.

The signing logic is kept in a separate utility function so it can be reused and tested independently.

### 5. API Validation and Documentation

Django REST Framework serializers are used to validate incoming request data.

For example, financial amounts use `DecimalField` rather than floating-point values. This avoids the precision problems associated with floating-point arithmetic.

The API also checks conditions such as:

- Positive transaction amounts.
- Existing recipient users.
- Sufficient available balance.
- Valid transaction request data.
- Valid webhook signatures.

`drf-spectacular` is included for API schema generation and documentation.

## Running the Project

The project uses Docker Compose to provide the main infrastructure dependencies, including PostgreSQL and RabbitMQ.

Create a local environment file based on the provided sample:

```bash
cp .sample.env .env
```

Review the environment variables and configure the payment gateway secret before running the application.

Start the services:

```bash
docker compose up --build
```

The application is configured to run on port `8000`.

## API Overview

The main API endpoints are organized under `/api/v1/`.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/login/` | Obtain JWT tokens |
| GET | `/auth/user/` | Access user information |
| GET | `/transactions/` | Retrieve transaction history |
| GET | `/transactions/ledger/` | Retrieve ledger entries |
| POST | `/transfers/` | Transfer funds between users |
| POST | `/withdrawals/` | Request a withdrawal |
| POST | `/webhooks/deposit/` | Process a deposit webhook |

Protected financial endpoints require a valid JWT access token.

The deposit webhook uses its own signature verification mechanism.

## Testing

The project includes tests covering the main financial operations.

The current test coverage includes:

- Successful deposits.
- Invalid and missing webhook signatures.
- Duplicate deposit requests.
- Invalid transaction amounts.
- Successful internal transfers.
- Insufficient balance.
- Transfers to the same user.
- Duplicate transfer requests.
- Withdrawal requests.
- Wallet balance consistency.

There is also a concurrency-focused test that checks whether repeated transfers preserve the expected wallet balances and prevent negative balances.

To run the tests:

```bash
uv run pytest
```

## What I Would Improve With More Time

There are a few areas I would prioritize before considering this implementation suitable for a real payment system.

### 1. Complete the Withdrawal Lifecycle

The current withdrawal implementation is intentionally simplified.

I would improve the lifecycle by separating the reservation of funds from the final settlement.

When a withdrawal succeeds, the locked amount should be permanently deducted from the wallet. When it fails, the amount should be returned to the available balance.

I would also introduce proper handling for gateway timeouts, duplicate callbacks, and unexpected task failures.

### 2. Improve Authentication and Authorization

The current login endpoint identifies users by their user ID, mainly to simplify testing.

This is not suitable for a real application.

I would replace it with a proper credential-based authentication flow, introduce user registration where required, and review permissions for every endpoint.

### 3. Strengthen Ledger Immutability

The ledger is designed to be immutable, but I would enforce this more strictly.

I would prevent updates and deletions at the application and database levels, rather than relying only on model-level behavior.

I would also add reconciliation checks to compare wallet balances against the accumulated ledger entries.

### 4. Improve Idempotency Handling

The current implementation provides basic duplicate request protection.

With more time, I would introduce a dedicated idempotency record with an explicit lifecycle, request status, expiration policy, and stored response.

This would make retry behavior more predictable, especially when external payment providers are involved.

### 5. Improve Background Task Reliability

I would introduce a more robust task dispatching strategy, such as the transactional outbox pattern.

This would address the situation where a database transaction succeeds but publishing the corresponding background task fails.

I would also add structured logging, monitoring, and better visibility into failed or stuck transactions.

### 6. Expand Testing

The existing tests cover the main business scenarios, but I would add more integration and concurrency tests.

In particular, I would test concurrent requests against PostgreSQL using separate database connections, rather than relying only on simulated sequential operations.

I would also add tests for task retries, gateway failures, duplicate webhooks arriving simultaneously, and transaction rollback scenarios.

### 7. Improve Financial Data Validation

I would introduce stricter currency validation, configurable currency precision, and additional database constraints.

I would also review all financial operations to make sure that every balance change has a corresponding ledger entry and that the two always remain consistent.

---

## Final Thoughts

For this assignment, I focused on getting the main financial concepts right before introducing more architectural complexity.

The most important decisions were separating transactions from ledger entries, protecting wallet updates with database locking, handling duplicate requests through idempotency, and moving withdrawal processing to a background task.

The implementation is a starting point rather than a complete payment platform. With more time, I would focus first on the withdrawal lifecycle, authentication, ledger guarantees, and more realistic concurrency and failure testing.

Those improvements would make the system more reliable and bring it closer to the requirements of a real-world financial application.