# Shadow Modules and Gray Promotion

> [!TIP]
> **When to read this**: When you need to perform a gray release—run a new version in parallel with the live version, compare behaviors, and promote or roll back. Skip if not needed; it won’t affect other features.

> **What you'll learn**: The five isolation gates of shadow modules, alignment methods for behavior diff, the `promote` promotion and rollback process, and honest boundaries that the framework cannot prevent.
>
> **This section does not cover**: The general hot-reload and ownership cleanup mechanisms for regular modules (see [Ownership (owner) System](ownership.md)).

A **shadow** is a **new version** of the same module, running in parallel with the live version under an independent owner (e.g., `roll_shadow`). It receives **copies** of real events, and its outbound actions are **intercepted and recorded** instead of being truly sent—allowing behavior comparison between the two versions in `shadow_diff`. After confirming there are no issues, you can `promote` to make the shadow version live or `dismiss` to discard it at any time. **No code changes are needed**; the entire process is driven by runtime APIs: similar to `load / unload / reload`, these operations can be called directly via Dashboard or custom management modules, with no configuration required.

{!--< tips >!--}
1. Start: ``await sdk.module.shadow_start("roll", source="path/to/v2")``
   ——The new version runs in parallel with the old version under an independent owner (default is the source path name).
2. The shadow does not participate in real distribution or dependency graphs: commands with the same name go into the shadow directory, routes are only registered but not mounted, lifecycle events are broadcast silently, platform event method injection does not take effect, and `module.call` and dependency resolution still point to v1.
3. Promotion is always confirmed by a human: ``await sdk.module.promote_shadow("roll")``, and if it fails, the old instance automatically rolls back to continue serving; ``dismiss_shadow`` can be called at any time to abandon the shadow.
{!--< /tips >!--}

The shadow owner defaults to the source path name; if the path name is empty, invalid, or **the same as the module being grayed** (when uploading a whl with the same name as the source directory), the owner reverts to ``<module_name>_shadow``.

## Quick Start

```python
# v2 code: Standard module writing, with zero shadow awareness (any directory, e.g., downloads/roll_v2/)
```

```python
# In the live robot (called via Dashboard or management module), start gray release in one line:
await sdk.module.shadow_start("roll", source="downloads/roll_v2")
# → The shadow runs in parallel with v1 under an independent owner "roll_v2", and outbound actions are intercepted and recorded.

# During trial, compare behaviors:
report = sdk.module.shadow_diff("roll")
# {"shadow_owner": "roll_v2", "count": 3, "aligned": [...]}
```

- **v1 actual sending**: Events from the inbox (transcript) of the bot timeline
- **v2 intended sending**: The shadow's ledger (what was recorded as "wanted to send")
- Both are aligned by `trace_id`—for the same message, it's clear whether each version triggered or didn't trigger, what they wanted to send vs. what was actually sent.

After confirming there are no issues, promote:

```python
await sdk.module.promote_shadow("roll")   # Promote, with automatic rollback to v1 if it fails
await sdk.module.dismiss_shadow("roll")   # Or: discard the shadow
```

## Five Isolation Gates

| Gate | Mechanism |
|----|------|
| Event Copy | The shadow handler receives an **independent copy** of events (with a `shadow` tag)—changes, claims, or propagation stops made by the shadow only affect the copy, not the original event chain |
| Outbound Gate | All `Send` DSL and `Api` calls by the shadow are intercepted and recorded (with fake successful responses), not actually sent—the shadow will not send duplicate replies |
| Storage Overlay | KV writes by the shadow go into an in-memory overlay layer and are discarded from the database; reads first check the overlay, and if not found, they transparently access the real database (gray testing runs against real data); deletes are recorded as tombstones |
| Route Shielding | HTTP/WS/SSE routes of the shadow are only registered but not mounted; commands with the same name go into the shadow command directory, and platform event method injection does not take effect |
| Silent Lifecycle | The shadow does not broadcast its own lifecycle events, nor does it participate in the ecosystem dependency graph (`module.call` and dependency resolution still point to v1, to avoid depending on incomplete versions) |

Configuration Inheritance: The shadow **inherits the original module's configuration section** by default (otherwise gray testing would be distorted). After promotion, the configuration takes effect in place.

## Honest Boundaries (Unpreventable)

- All framework-based sending, API, KV storage, and unified HTTP client calls **can be intercepted**; however, modules that bypass the framework by starting `aiohttp` directly or opening threads to write to external systems cannot be intercepted.
- **ORM reads and writes are not covered by the overlay semantics** (line-by-line overlay cannot be cleanly implemented at the SQL level)—it is recommended to avoid relying on ORM writes during shadow testing.
- **The shadow source is a local path**: The new version code is imported via path and loaded under an independent owner. The source and the already-installed package with the same name coexist—the shadow imports via a prefixed alias key, and submodules inside the package resolve to the shadow directory, leaving the installed package unaffected (this is the case when gray testing by uploading a whl with the same name).
- If the shadow source package uses **absolute imports of its own package name** (`from mypkg import x`, `import mypkg.y`), the resolved modules are still the old versions from the installed package—only relative imports (`from . import x`) resolve to the shadow directory. For complete gray testing of inter-referenced modules within the package, relative imports are required.
- The leak auditor (`sdk.module.audit`) can see the shadow resource ownership; side effects that bypass the framework at least won't be silent.

## Promotion and Rollback

The `promote` process: Take a snapshot of the current version (including cascading dependents) → Fully unload → The shadow instance exits → The shadow registers and loads under the original name → If any step fails, automatically roll back, and the old instance continues serving (best-effort semantics: side effects executed in `on_unload` are irreversible, and after rollback, the old instance is in a finalized state). Resources bound to the promoted shadow are recycled, and the binding is released. The original module's configuration section takes effect in place. `dismiss` follows the standard unload process (executing the shadow's `on_unload`), leaving no residual instance.

**Persistence Reminder**: `promote` is a runtime switch—after restart, v2 will still run, but you need to **persistently install** the new version (`pip install -U` the new version / replace the plugin file). The runtime switch does not handle package management for you. The Dashboard's "Promote and Persist" will automatically install the uploaded whl file in the background after successful promotion, automating this step; regular `promote` does not persist.

## Three Hard Boundaries

| Boundary | Description |
|------|------|
| pip exclusivity | During the shadow period, **only unpacking** is allowed: the whl file is saved to `shadows/<module>/` for use in persistent installation after promotion. The shadow does not pip install during its run, avoiding overwriting installed packages and causing drift in live behavior |
| `promote` without persistence | `promote_shadow` only performs a runtime switch, not writing to the package manager; after restart, it reverts to v1 (the configuration still points to the old version). To keep v2 after restart, use "Promote and Persist" or manually `pip install` |
| Third-party dependencies = already installed version in the process | The third-party libraries imported by the shadow use the **already installed version in the current process**; new dependencies declared in the whl are not automatically installed, and missing dependencies cause the shadow to fail to load (errors are thrown as-is) |

> whl ingestion, `list_shadows`, and "Promote and Persist" (`shadow_ingest_whl` / `shadow_promote_persist` / `shadow_persist_status`) require ErisPulse **2.12+**; older SDK versions automatically downgrade to basic shadow (unpacking and starting only, no persistence), and Dashboard capability detection automatically switches.

Operations query interface: `sdk.module.list_shadows()` returns all currently bound `{original module name: shadow owner name}`, for Dashboard or script aggregation display.

The implementation of whl ingestion and "Promote and Persist" belongs to the SDK: unpacking, saving, and pip orchestration follow SDK version evolution, and Dashboard is only the calling interface.

## Related Documents

- [Ownership (owner) System](ownership.md) — The mechanism foundation for shadow modules running under independent owners
- [Interaction Sessions](interaction.md) — `trace_id` and inbox (the data source for diff alignment)
- [Scope](scope.md) — Event admission and outbound control interface