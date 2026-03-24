# Phase 2: Implementation Plan

## Top-level files

- `pyproject.toml`: packaging, dependencies, pytest, Alembic config
- `README.md`: setup and operational overview
- `.env.example`: required environment variables
- `Dockerfile`: container deployment
- `docker-compose.yml`: local container execution
- `alembic.ini`: Alembic runtime config
- `deploy/systemd/super-ticket.service`: systemd service example

## `bot/core`

- `config.py`: environment-backed settings and runtime options
- `container.py`: dependency wiring for repositories, services, workflows, metrics
- `logging.py`: structured logging setup
- `metrics.py`: metrics sink interfaces and no-op implementation
- `exceptions.py`: shared application exceptions

## `bot/domain`

- `enums.py`: ticket states, action types, policy enums
- `entities.py`: dataclasses for config aggregates and runtime projections
- `errors.py`: domain-specific exceptions
- `state_machine.py`: centralized transition rules
- `policies.py`: RBAC and ticket action authorization
- `naming.py`: channel naming template preview and sanitization
- `validation.py`: config aggregate validation and diagnostics

## `bot/db`

- `base.py`: SQLAlchemy declarative base
- `models.py`: ORM tables
- `session.py`: async engine/session factory
- `repositories/interfaces.py`: repository protocols
- `repositories/sqlalchemy.py`: SQLAlchemy repository implementations
- `migrations/env.py`: Alembic env
- `migrations/script.py.mako`: Alembic template
- `migrations/versions/*.py`: schema revisions

## `bot/services`

- `locks.py`: pluggable lock manager
- `idempotency.py`: DB-backed idempotency service
- `config_service.py`: draft/publish/rollback and config mutations
- `counter_service.py`: scoped counter allocation and preview
- `permission_service.py`: policy resolution helpers
- `ticket_service.py`: create/close/delete/reopen/claim/assign/member actions
- `transcript_service.py`: export orchestration and deduplication
- `workflow_service.py`: workflow registry and action execution
- `recovery_service.py`: startup repair logic
- `diagnostics_service.py`: config-check and orphan repair diagnostics

## `bot/discord_app`

- `custom_ids.py`: versioned component custom ID codec and validation
- `bot.py`: Discord client/bootstrap
- `bootstrap.py`: startup entrypoint
- `cogs/admin.py`: admin slash commands
- `cogs/runtime.py`: runtime fallback commands
- `views/panels.py`: persistent panel view
- `views/ticket_actions.py`: persistent ticket action view

## `bot/workflows`

- `base.py`: workflow protocol and execution context
- `registry.py`: workflow registration
- `application.py`: example accept/reject workflow

## `bot/exporters`

- `html_transcript.py`: HTML export builder

## `bot/templates`

- `engine.py`: safe placeholder renderer
- `localization.py`: locale resource loader
- `locales/en.json`: English strings
- `locales/ru.json`: Russian strings

## `bot/utils`

- `datetime.py`: UTC helpers
- `hashing.py`: stable hashes for idempotency/signatures

## `tests`

- `unit/test_state_machine.py`
- `unit/test_counter_service.py`
- `unit/test_idempotency.py`
- `unit/test_permissions.py`
- `unit/test_templates.py`
- `unit/test_config_validation.py`
- `unit/test_workflow_service.py`
- `integration/test_recovery_service.py`

## Dependency boundaries

- `discord_app` can depend on `services`, `templates`, `core`
- `services` can depend on `domain`, `db.interfaces`, `templates`, `exporters`, `workflows`, `core`
- `db` can depend on `domain` projections for mapping, but not on `discord_app`
- `domain` must not depend on any other project layer
- `workflows` depend on service contracts, not Discord-specific view code

