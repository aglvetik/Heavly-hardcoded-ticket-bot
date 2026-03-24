# RISE Ticket Bot Technical Documentation

## 1. Scope

This project is a single-guild, hardcoded Discord ticket bot for the RISE server.

It is intentionally not a generic SaaS bot. Runtime behavior is fixed around one production guild, one set of ticket types, one panel, one constants file, and one operational workflow.

## 2. Architectural Style

The current system is a small modular monolith:

- one Python process
- one Discord bot client
- one SQLite database
- one constants module
- one ticket lifecycle service
- one transcript service

There is no setup wizard, no multi-server config layer, and no plugin architecture.

## 3. Main Files

### `bot/core/rise_constants.py`

Single source of truth for hardcoded runtime values:

- guild ID
- panel channel ID
- rules/help channel ID embedded in panel text
- ticket category ID
- transcript channel routing
- role IDs for ping and access
- ticket specs
- numbering starts
- lifecycle texts
- slash-command labels

### `bot/discord_app/bootstrap.py`

Process entrypoint:

- loads environment
- resolves token and database URL
- validates/recreates SQLite if needed
- initializes tables
- starts the Discord bot

### `bot/discord_app/bot.py`

Discord runtime shell:

- constructs the bot
- loads slash commands
- restores persistent views
- ensures the main panel exists
- syncs application commands

### `bot/discord_app/views/panels.py`

Owns the public main panel:

- embed
- button layout
- modal launching

### `bot/discord_app/views/ticket_actions.py`

Owns ticket action views:

- open-ticket close button
- close-confirmation buttons
- closed-ticket reopen/delete buttons

### `bot/discord_app/cogs/runtime_commands.py`

Owns the runtime slash commands:

- `/close`
- `/delete`
- `/add`
- `/remove`
- `/transcript`
- `/rename`
- `/changegroup`

### `bot/services/ticket_service.py`

Core runtime state machine:

- ticket creation
- permission overwrites
- close/reopen/delete
- `/changegroup`
- UI reconciliation
- persistent authoritative message tracking

### `bot/services/transcript_service.py`

Transcript pipeline:

- reads ticket channel history
- renders HTML transcript
- syncs transcript message in transcript channel
- syncs DM transcript message when possible

### `bot/db/models.py`

Database schema and engine setup:

- SQLAlchemy models
- engine/session creation
- SQLite schema validation and backup/recreate logic

## 4. Database Model

The runtime persists one row per non-deleted ticket.

Important fields:

- `id`
- `guild_id`
- `number`
- `type`
- `creator_id`
- `channel_id`
- `state`
- `action_message_id`
- `close_confirm_message_id`
- `close_notice_message_id`
- `close_progress_message_id`
- `close_result_message_id`
- `closed_message_id`
- `transcript_channel_id`
- `transcript_message_id`
- `dm_channel_id`
- `dm_message_id`

This is the minimum state needed to keep lifecycle transitions deterministic after:

- close/reopen cycles
- `/changegroup`
- transcript refresh
- restart

## 5. Ticket Type Model

Ticket types are defined in `TICKET_SPECS`.

Each spec contains:

- button label, emoji, style, row
- counter start
- channel naming prefix
- embed title/body/color
- transcript destination channel
- modal definition
- summary category label
- initial mention message template

Current supported types:

- `report`
- `question`
- `vip`
- `hr`
- `admin_complaint`
- `event`

## 6. ID and Role Centralization

All hardcoded IDs remain in `bot/core/rise_constants.py`.

That file contains:

- server and panel IDs
- ticket category ID
- transcript routing IDs
- global all-ticket access roles
- per-type ping roles
- per-type work/access roles
- numbering defaults

Per-type routing is expressed through:

- `TICKET_TYPE_ROLE_RULES`
- `get_ping_role_ids(ticket_type)`
- `get_work_role_ids(ticket_type)`
- `get_all_effective_access_role_ids(ticket_type)`

## 7. Permission Model

When a ticket is created or regrouped, overwrites are built from:

- creator
- bot member
- `GLOBAL_ALL_TICKETS_ROLE_IDS`
- current ticket type `work_role_ids`

The creator keeps access while the ticket is open.

When the ticket closes:

- creator visibility is removed
- staff access remains based on current ticket type plus global all-ticket roles

When the ticket reopens:

- creator visibility is restored
- current type-based access remains active

## 8. Channel Creation

New tickets are created in the fixed ticket category defined by `TICKET_CATEGORY_ID`.

Channel name comes from:

- the ticket type spec
- the next counter value

Channel topic stores a compact runtime marker:

- `rise-ticket:{type}:{number}`

## 9. Lifecycle

### Create

1. panel button is clicked
2. modal is submitted
3. counter is allocated
4. channel is created in the configured ticket category
5. ticket row is inserted into DB
6. first plain mention message is sent
7. type-specific embed is sent
8. answers block is sent
9. authoritative `action_message_id` is stored

### Close

1. ticket lock is acquired
2. runtime is reconciled
3. close-confirmation is cleared
4. state moves to `closed`
5. transcript is created or updated
6. creator access is removed
7. one close-status sequence is kept
8. one final closed-state block is kept
9. channel name changes to closed naming
10. tracked IDs are persisted

### Reopen

1. ticket lock is acquired
2. runtime is reconciled
3. if ticket is really closed, reopen continues
4. creator access is restored
5. old close-status messages are removed
6. old closed-state block is removed
7. one open control message is restored or recreated
8. channel name returns to current type open naming
9. state returns to `open`

### Delete

1. channel is deleted
2. DB row is deleted

## 10. Close Confirmation

The open close button does not close immediately.

It creates one tracked close-confirmation message with persistent buttons:

- confirm close
- cancel close

The confirmation message ID is stored in the ticket row. On restart, this view is restored only if the confirmation is still authoritative for the current open ticket state.

## 11. `/changegroup`

`/changegroup` is a hardcoded type conversion command.

It:

- changes ticket type
- allocates the next counter of the target type
- renames the channel according to the target type and current state
- rebuilds permission overwrites from target type access rules
- changes future transcript routing to the target type route

This means later close/reopen cycles always follow the current type, not the original type.

## 12. Persistent Views

The runtime restores persistent views from tracked authoritative message IDs:

- main panel
- open ticket control
- active close-confirmation
- closed ticket control

At restart:

1. surviving tickets are loaded
2. runtime state is reconciled
3. current authoritative message IDs are used to attach views

This prevents stale button bindings from old lifecycle cycles from becoming authoritative again.

## 13. Transcript System

The transcript system reads live Discord history on demand.

It produces:

- one HTML file
- one summary embed

Targets:

- transcript channel configured for current type
- creator DM when possible

Re-close behavior:

- existing transcript artifacts are updated instead of duplicated

If `/changegroup` moved the ticket to a different transcript destination, the tracked transcript association is switched to the new route.

## 14. Restart Safety

The lifecycle is designed to survive restarts by persisting the message IDs that matter:

- open control
- close confirmation
- close-status messages
- closed-state message
- transcript message
- DM transcript message

Without these IDs, repeated close/reopen cycles drift. With them, the bot can reattach authoritative views after restart.

## 15. Numbering and Migration

Counter starts are defined in `TICKET_SPECS` via `counter_start`.

If the bot is deployed into an already live environment, the main manual migration task is to set these values so numbering continues from the previous live bot.

No runtime migration wizard exists. This is intentional.

## 16. Current Assumptions and Limitations

- one production guild
- one bot process
- SQLite backend
- no dynamic config UI
- no multi-guild tenant model
- no generic workflow engine

This is acceptable because the project is intentionally optimized for one RISE deployment rather than for reuse.
