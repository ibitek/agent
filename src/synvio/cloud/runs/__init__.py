"""Kaelia run core: one coherent envelope over the existing task machinery.

Boundaries (each module depends only on the ones listed):

* ``state``   - pure state machine, derived from a stored task row.
* ``events``  - pure event contract: stable ids, cursor, channels.
* ``cost``    - pure preflight estimate and measured-cost view.
* ``adapter`` - execution port. The production adapter wraps the existing
  task creation, worker and pause machinery; tests use a fake.
* ``executors`` - the coordinator's choice of who does the work (Codex,
  web builder, OpenJarvis developer agent, checks) behind one ``RunContext``
  for events, the spending limit and cancellation. Used by ``worker``.
* ``openjarvis`` - OpenJarvis research adapter and an offline capability probe.
* ``service`` - idempotent orchestration over an adapter and the store.
* ``api``     - thin FastAPI router (``/api/runs``).

Nothing here changes the Redis schema: a run *is* a task, seen through a
stable contract. Older tasks are therefore readable as runs unchanged.
"""
