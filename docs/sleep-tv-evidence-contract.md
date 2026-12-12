# Sleep-TV deadline and evidence contract

- Status: implemented for technical testing; not released, installed, or live verified
- Date: 2026-08-30
- Tracking: [Levtos/benni-core-state#59](https://github.com/Levtos/benni-core-state/issues/59)
- Integration version: `0.19.6`
- Evidence contract: `1.0.0`

Media Apply is the sole owner of the physical TV action and its timing. Entering
`provisional_sleep` with the canonical TV Master active creates an absolute
`now + 45 min` deadline. A physical extension adds 45 minutes to the current
deadline. Manual PS→S resets the deadline to a fresh `now + 45 min`; switching
the TV on during PS/S does the same without waking Bio.

Only the canonical TV Master can certify TV state. `unknown`,
`unavailable`, a WebOS/network disconnect, or a failed turn-off command never
counts as off. Verified off starts a ten-minute continuous confirmation window;
active or unavailable input breaks that window. The public
`sensor.benni_media_apply_sleep_tv_evidence` reports:

- state `inactive | tv_active | confirming_off | off_confirmed | unavailable`
- `sleep_reference_start`, absolute `deadline`, and `timer_source`
- `off_confirmed_since`, `off_confirmed_at`, remaining confirmation seconds
- `tv_state_quality`, command/warning markers, and contract version

Deadline, confirmation timestamps, reference, and exactly-once markers are
stored in Home Assistant storage. Startup reloads the record before the first
coordinator refresh, reconciles current canonical TV truth, schedules remaining
wall-clock time, and does not blindly repeat a marked deadline action. Leaving
PS/S cancels both deadline and confirmation.

## Pre-Sleep wake signals in v0.19.19

[Levtos/control#79](https://github.com/Levtos/control/issues/79) extends the
existing timer and TV-evidence contract to `1.1.0`. Use the integration's
entity configuration to select an optional hallway binary sensor and, if
needed, override the default Denon volume player. Existing bindings remain
valid. The hallway signal is a fresh `off ? on` edge between usable reports.

A real volume change is recognized from two usable `volume_level` reports
while the player is on and its source is stable. Apply labels its dispatched
volume commands with HA contexts and records the targets in the existing
store. State reports carrying an Apply context, automation context or
matching context-less echoes within two minutes are rejected. The Denon
match covers its HTTP and Telnet volume quantization. An explicit fresh HA
user context can identify a manual action despite a matching target.
A context-less report that matches a recent target is ambiguous and R24
rejects it. Source changes, startup/restore, availability changes and
identical values do not count as interaction.

During `provisional_sleep` each accepted event replaces the absolute
deadline with event time plus 45 minutes and invalidates the previous
warning and shutdown markers. A signal while the TV Master confirms off
restarts the ten-minute off-confirmation window. R24 keeps the new deadline
while confirmation runs and pauses the warning and shutdown tasks. If the
TV is switched on during that window, it resumes the same absolute deadline.
If the TV stays confirmed off for the new window, R24 publishes
`off_confirmed` and clears the deadline as before. Unknown TV truth breaks
continuity. R12 cannot reopen a screen episode while this wake reset is being
confirmed with the TV off. The two signals are ignored in confirmed and
inferred `sleep`. The physical button still adds the existing extension.

Evidence attributes include `last_wake_signal`, `last_wake_origin`,
`last_wake_at` and `volume_wake_rejection`. `deadline` and `timer_source`
show the current timer and reset reason.

The existing warning remains apply-gated. The timer is observed in Shadow, but
the TV service call occurs only when `apply_enabled` is true. Media Apply does
not decide or write Bio-State; Core State consumes the evidence entity.
