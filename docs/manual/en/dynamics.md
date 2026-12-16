# Dynamics and collisions

**FK Dynamics** adds follow-through to an unbranched **FK** chain. Use **Generate RIG** to add or remove the mechanism. **Tweak Dynamics** works on **Deform** + **Tweak**, even without **FK**. For a whip, start with one bone, set **Subdivide Bones** to 15 and generate 16 segments. Once the layout exists, refresh **Tweak Dynamics** with **Regenerate**.

## Tune the motion

On **META**, raise **Stiffness** to pull the chain back towards the animated pose, **Damping** to stop oscillation sooner and **Gravity** to pull towards world −Z. Refresh with **Regenerate RIG**.

In Pose Mode animate **Influence** between 0 (original pose) and 1 (simulation). A selected **FK** link has a multiplier: 0.8 for the chain × 0.5 for the link gives 40% local influence. The parent still moves.

## Hair against shoulders

Enable **Collision** under the relevant dynamics system. Pick a **Collection** of simple shoulder and head meshes and set **Radius** to the clearance in world units. Nested collections and evaluated mesh deformation are considered. Avoid meshes driven by these same dynamic links. Keep the fixed base outside the collider.

Replay from the start. Contact is tested on links, not every hair vertex; fast motion may skip a collision. For repeatable out-of-order rendering, use **FK** with **Only Selected** off for **FK Dynamics**, or **Bake Dynamics** when **Tweak Dynamics** is present in [Shot_Retarget](retarget.md). Select the original Action to resume live motion.
