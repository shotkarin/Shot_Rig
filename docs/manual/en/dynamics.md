# Dynamics and collisions

**FK Dynamics** adds follow-through to an unbranched **FK** chain. Use **Generate RIG** to add or remove the mechanism. **Deform** is optional.

Enable **Tweak** to use **Tweak Dynamics**. Neither **FK** nor **Deform** is required. If the **Tweak** points already exist, click **Regenerate RIG**. Use **Generate RIG** if you change **Tweak**, **Deform** or the segment count.

- **Without Deform**, the **Tweak** points move, but the link creates no **DEF** bone and does not directly deform the mesh. **Collision**, **Force Fields** and baking with **Tweak & BB** still work.
- **In a mixed chain**, enable **Tweak Dynamics** on each block you want to simulate. A non-deforming link can connect two skinned sections through shared **Tweak** points. If both chains end at the same moving point, the skinned chain controls it.
- **To subdivide one bone**, enable **Deform**. For a whip, set **Subdivide Bones** to 15 to create 16 links.

## Tune the motion

For **FK Dynamics** and **Tweak Dynamics**, chain and link **Influence** default to **1.0**, independently of **Stiffness**. **Keep RIG Overrides → Constraints** preserves edited values.

On **META**, raise **Stiffness** to pull the chain back towards the animated pose, **Damping** to stop oscillation sooner and **Gravity** to pull towards world −Z. Refresh with **Regenerate RIG**.

In Pose Mode select an **FK** bone or a moving **Tweak** point. The first **Influence** slider controls the chain. The second multiplies it for the selected link: 0.8 × 0.5 gives 40% local influence. At zero, the link follows its parent without adding its own simulated bend.

For **Tweak**, the selected point controls the link ending there in the direction of simulation. The fixed anchor has no local multiplier.

## If playback slows down

Set the chain's **Influence** to 0 and compare playback over the same frames. If the scene is still slow, lower the **Multires** viewport level and temporarily disable heavy hair objects using the monitor icon in the **Outliner**. The eye icon alone may leave geometry evaluation active. Keep collision objects enabled.

**FK Dynamics** can use recently visited frames to speed up repeated playback. Edits still trigger a fresh calculation. This does not replace [baking dynamics](bake-dynamics.md).

## Force fields

1. On **META**, set **Force Fields** to 1 under **FK Dynamics** or **Tweak Dynamics**. The default is 0, which ignores fields. If both systems are active, start with one response to avoid doubling the effect.
2. Click **Regenerate RIG**. Use **Generate RIG** if you just enabled **FK Dynamics** for the first time.
3. In Object Mode, choose **Shift + A → Force Field → Wind**. Aim the field's local **+Z** across the chain and try **Strength** = 5. Check that the rig's **Influence** is above zero.
4. Move or rotate the field or adjust **Strength** without regenerating. Keyframe **Strength** for gusts. Enable **Max Distance** under the field's falloff settings to limit its reach.

**Wind** blows along local **+Z**, **Force** pushes or pulls, **Vortex** swirls around the axis and **Turbulence** produces time-varying disturbances. Fields in the current view layer must affect location. Avoid parenting a field to the links it affects.

When **Force Fields** is above zero, **Collection** appears below it. Leave it empty for the whole view layer or choose separate collections for **FK** and **Tweak** in the same block. Subcollections are included. If a collection is renamed or deleted, select it again and run **Regenerate RIG**. The **Collision** collection is independent.

### Additional fields

| Field | How to test |
|---|---|
| **Magnetic** | Swing the chain. Moving links deflect perpendicular to their velocity and the local **Z** axis. |
| **Drag** | Compare oscillation decay at different **Linear** and **Quadratic** settings. No effect at rest. |
| **Harmonic** | Set the equilibrium distance with **Rest Length** and adjust **Damping**. |
| **Charge** | Reverse the sign of **Strength**. Links act as unit positive charges. |
| **Lennard-Jones** | Links repel near the center and attract farther away. Empty display size sets the equilibrium distance. |
| **Texture** | Assign a texture. Use varying intensity for **Gradient** and color channels for **RGB** or **Curl**. |
| **Curve Guide** | Use a curve without bevel. Links pull towards and along the nearest segment. |
| **Fluid Flow** | Select a gas domain with **Adaptive Domain** off. Simulate the gas first. Liquid domains are not supported. Large grids need more time and memory. |

Shot_Rig samples the midpoint of each link, including subdivided **Tweak** segments, and bends it without stretching. This approximates rather than replicates Blender particle physics. **Boid**, surface emission and some native field settings are not supported.

## Hair against shoulders

Enable **Collision** under the relevant dynamics system. Both **FK** and **Tweak** use the same rules:

- Leave **Collection** empty to use meshes in the current view layer with **Physics → Collision** enabled and the Collision modifier active in the viewport. Ordinary meshes are ignored.
- Select a **Collection** to use all its meshes, including child collections, even without Blender physics. If the collection is renamed or deleted, select it again or clear the field. Missing names never fall back to the whole scene.

Run **Regenerate RIG** after changing the **META** settings or upgrading a rig with an empty filter. To check contact, enable **Collision** on a simple mesh and move it towards a moving link.

Set **Radius** to the clearance in world units. Nested collections and evaluated mesh deformation are considered. Another bone on the same armature can animate the collider. With vertex group binding, even an empty group named after a simulation-dependent bone can exclude the entire mesh to prevent feedback. Use a simple proxy weighted only to independent bones such as the head and shoulders. Keep the fixed base outside the collider.

With **Collision** enabled, **Radius** appears next to the selected link’s influence. It starts at the **META** radius. Adjust it directly on the **RIG**. Enable [Keep RIG Overrides → Constraints](deform.md) to keep edits across rebuilds. On older rigs, run **Regenerate RIG** first.

Replay from the start. Contact is tested on links, not every hair vertex; fast motion may skip a collision. For out-of-order rendering, turn off **Only Selected** in [Shot_Retarget](bake-dynamics.md) and bake each active system: **FK** for **FK Dynamics**, **Tweak & BB** for **Tweak Dynamics**.

!!! video "Dynamics and mesh collisions"
    A video tutorial will be added here.
