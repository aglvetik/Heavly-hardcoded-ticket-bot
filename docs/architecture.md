# Phase 1: Architecture Analysis

## Requirement interpretation

This bot is treated as a public product instead of a one-off Discord server script.
That changes the architecture in four critical ways:

1. Configuration is a first-class domain aggregate and must be persisted independently
   from Discord UI artifacts.
2. Ticket lifecycle logic must be deterministic, idempotent, and recoverable.
3. Discord interactions are untrusted input and should be adapted into application
   requests after validation.
4. The system must be extensible for PostgreSQL, distributed locks, external metrics,
   and additional workflows without rewriting the core.

## Hidden edge cases and architectural risks

### Discord interaction risks

- Duplicate component interactions due to retries or latency.
- Message components surviving bot restarts while in-memory state is gone.
- Panel messages being deleted or moved manually.
- Channels existing in Discord but not matching the stored ticket state.
- Users pressing stale buttons after config changes.

### Data consistency risks

- Ticket creation partially succeeds after the reservation is written but before the
  channel is finalized.
- Counter updates racing under concurrent ticket creation.
- Config changes being partially applied if edits write straight to live records.
- Reopen/delete/export actions being repeated or retried concurrently.
- Staff notes and transcripts being duplicated under repeated submissions.

### Multi-guild and security risks

- Cross-guild data leaks if repository queries do not scope by `guild_id`.
- Permission logic accidentally relying only on Discord role checks in handlers.
- Custom IDs leaking internal information or being accepted without validation.
- Unsafe template execution or malformed template placeholders causing failures.
- Trusting Discord payload fields that should instead be cross-checked against DB state.

### Recovery and operability risks

- Reserved tickets left forever after process crashes.
- Ticket channels deleted manually without DB updates.
- Published panels referencing removed channels or messages.
- Migration drift between SQLite development and PostgreSQL production.

## Core architecture

The implementation uses four layers:

### `bot/domain`

- Pure business rules, enums, value objects, policies, and validators.
- Ticket state machine, naming sanitization, config validation, template validation.
- No Discord or SQLAlchemy imports.

### `bot/services`

- Application services and orchestration.
- Ticket creation/action flows, config management, recovery, diagnostics, workflows,
  idempotency, locking, metrics emission, transcript coordination.
- Depends on domain abstractions plus repository interfaces.

### `bot/db`

- SQLAlchemy models, session management, repositories, and Alembic migrations.
- Database is the system of record.
- Repositories return application/domain projections instead of leaking ORM concerns.

### `bot/discord_app`

- Slash commands, views, custom ID parsing, interaction adapters, and startup wiring.
- Converts Discord requests into service calls.
- No business rules should live here beyond input translation and response formatting.

## Configuration model

Guild configuration is stored as versioned JSON aggregates:

- `guilds` stores guild identity and timestamps.
- `guild_settings` stores pointers to the active and draft config versions.
- `config_versions` stores versioned configuration documents with `draft`,
  `published`, and `rolled_back` statuses.

The JSON config aggregate contains:

- localization settings
- ticket types
- panels and panel buttons
- workflow bindings
- permission policies
- naming rules
- transcript routes
- close/delete/reopen policies
- counter settings
- diagnostics flags

Why JSON config versions:

- naturally supports draft, validate, publish, and rollback
- avoids fragile partial writes across many tables during config editing
- keeps configuration snapshots auditable and easy to diff/export
- remains PostgreSQL-ready while still working well on SQLite

Runtime and operational data stay normalized in relational tables:

- tickets
- counters
- panel_publications
- transcripts
- staff_notes
- action_logs
- recovery_events
- idempotency_keys

## Domain model

### Core entities

- `GuildRef`
- `GuildSettings`
- `ConfigAggregate`
- `TicketTypeConfig`
- `PanelConfig`
- `PanelButtonConfig`
- `PermissionPolicy`
- `WorkflowBinding`
- `CounterConfig`
- `TicketRecord`
- `TranscriptRecord`
- `StaffNoteRecord`
- `ActionLogRecord`
- `RecoveryEventRecord`

### Primary keys

- Use UUID4 strings for domain identifiers that can appear in custom IDs.
- Use Discord snowflakes only for Discord-side objects.
- Ticket numbers are human-facing counters, separate from ticket primary keys.

## Ticket state machine

Supported states:

- `reserved`
- `open`
- `pending`
- `waiting_user`
- `waiting_staff`
- `closed`
- `archived`
- `orphaned`
- `failed`
- `deleted`

Rules:

- State mutations happen only via `TicketStateMachine`.
- All transitions emit an action log entry.
- Illegal transitions raise a domain error.
- `deleted` is terminal.
- `reserved` can only move to `open`, `failed`, or `orphaned`.
- `closed` can reopen to `open` or move to `deleted`/`archived`.
- `orphaned` and `failed` can be repaired to `open` only through recovery actions.

## Locking and idempotency model

Lock scopes:

- `counter:{guild_id}:{scope}:{scope_id}` for counter allocation
- `ticket-create:{guild_id}:{user_id}:{ticket_type_id}` for duplicate creation prevention
- `ticket-action:{ticket_id}` for close/delete/reopen/claim/assign/update actions
- `workflow:{ticket_id}:{workflow_action}` for one-shot workflow actions

Idempotency scopes:

- `interaction:{interaction_id}`
- `ticket-action:{ticket_id}:{action}:{actor_id}`
- `transcript:{ticket_id}:{mode}`
- `staff-note:{ticket_id}:{content_hash}:{actor_id}`

Initial implementation:

- in-process async lock manager with pluggable interface
- DB-backed idempotency table with unique constraints
- service layer composes both so the design can later move to Redis or Postgres advisory locks

## Ticket creation transaction model

1. Validate guild config and permissions.
2. Acquire create lock.
3. Check idempotency key and existing open/reserved ticket rules.
4. Create reserved ticket record in a transaction.
5. Acquire counter lock and allocate the next number transactionally.
6. Create Discord channel and set permissions.
7. Finalize ticket state to `open` and persist Discord IDs.
8. Send intro messages and action view.
9. Release locks.

Failure handling:

- If Discord channel creation fails, mark reservation `failed` and log recovery metadata.
- If channel exists but finalization fails, attempt compensating channel delete.
- If compensation fails, mark ticket `orphaned` and emit a recovery event.

## Recovery model

Startup recovery performs:

- persistent view registration from published panels and active ticket actions
- reserved-ticket sweep for stale reservations
- channel existence checks for non-deleted tickets
- panel publication integrity checks
- recovery event logging for every detected issue and repair attempt

Manual diagnostics commands can:

- validate config integrity
- preview naming/counter outputs
- repair orphaned tickets
- mark irreparable records explicitly

## Slash command surface

Top-level group: `/ticket`

Admin commands:

- `/ticket panel create`
- `/ticket panel edit`
- `/ticket panel publish`
- `/ticket type create`
- `/ticket type edit`
- `/ticket type list`
- `/ticket config view`
- `/ticket config draft`
- `/ticket config publish`
- `/ticket config rollback`
- `/ticket counter view`
- `/ticket counter set`
- `/ticket counter preview`
- `/ticket workflow bind`
- `/ticket transcript export`
- `/ticket permissions view`
- `/ticket debug config-check`
- `/ticket debug repair-orphans`

Runtime actions are primarily button-driven, with command fallbacks where helpful.

## UI/view strategy

- Published panels use persistent views with stable custom IDs.
- Ticket action bars are generated from DB-backed ticket state.
- Modals are used for reasons, notes, and guided edits.
- Embeds/text are rendered through the template engine and localization resources.
- Views never contain the source of truth; they only encode enough information to route
  to services.

## Workflow plugin contract

Workflow modules implement:

- `workflow_type` identifier
- action definitions
- validation hook
- execution hook receiving a service context
- idempotent one-shot behavior when required

The example bundled workflow is an application workflow with `accept` and `reject`.

## Transcript/export contract

Transcript export pipeline:

1. fetch ticket metadata from DB
2. fetch messages from Discord channel if present
3. render sanitized HTML
4. store transcript metadata in DB
5. optionally send the artifact to configured destinations

The exporter is abstracted so JSON/PDF export can be added later.

## Migration strategy

- SQLAlchemy 2.x declarative models
- Alembic migrations under `bot/db/migrations`
- initial SQLite-friendly schema
- types chosen to stay PostgreSQL-compatible
- no destructive shortcuts; rollback paths rely on migrations and backups

## Test strategy

Unit tests:

- ticket state machine transitions
- counter allocation logic
- idempotency behavior
- permission policies
- template rendering/validation
- config validation
- workflow action one-shot protection

Integration tests:

- SQLite repository behavior
- recovery service mismatch handling
- config draft/publish/rollback persistence

