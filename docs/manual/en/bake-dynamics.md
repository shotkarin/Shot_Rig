# Bake dynamics

## Bake order

Turn off **Only Selected** and set the frame range. If both systems are active, click **FK**. Compatible chains switch to **FK** and the new Action records **FK Dynamics**. **Tweak Dynamics** stays live.

Keep the resulting Action active and click **Tweak & BB** for the same range. The final Action keeps the **FK** keys and adds **Tweak** and **BB** motion including **Tweak Dynamics**. On a rig without **FK**, use this step alone.

**Only Selected** skips dynamics. See [Dynamics and collisions](dynamics.md).

## Resume simulation

When baking creates a new Action, its name gets a ` - Baked` suffix. Blender numbers duplicate names. **Info** shows the previous and new names. Select the original Action from before the first bake to resume both simulations.

Deleting keys from a baked Action does not resume simulation. After switching back to the original Action, play from the start.

!!! video "Baking FK and Tweak in sequence"
    A video tutorial will be added here.
